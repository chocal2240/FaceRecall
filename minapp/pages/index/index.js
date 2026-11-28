const SAMPLE_INTERVAL = 550

function centerFace(faces) {
  const distance = ({ box: [x, y, w, h] }) => Math.hypot(x + w / 2 - 0.5, y + h / 2 - 0.5)
  return faces.reduce((best, face) => !best || distance(face) < distance(best) ? face : best, null)
}

function sameFace(first, second) {
  if (!first || first.name !== second.name) return false
  const [x, y, w, h] = first.box
  const [u, v, a, b] = second.box
  return Math.abs(x + w / 2 - u - a / 2) < Math.max(w, a) * 0.6 &&
    Math.abs(y + h / 2 - v - b / 2) < Math.max(h, b) * 0.6
}

function faceLabel(face) {
  return face.name ? [face.name, face.position].filter(Boolean).join(' - ') :
    face.status === 'too_small' ? '人脸太小' : '未识别'
}

Page({
  data: {
    server: '',
    scanning: false,
    choosing: false,
    status: '填入识别服务地址，再开始扫描。',
    label: '',
    preview: '',
    faces: [],
  },

  onLoad() {
    this.setData({ server: wx.getStorageSync('facerecall-server') || '' })
  },

  editServer(event) {
    this.setData({ server: event.detail.value })
  },

  getServer() {
    const server = this.data.server.trim().replace(/\/+$/, '')
    if (!/^https?:\/\/[^/?#\s]+$/.test(server)) {
      this.setData({ status: '请输入含 http:// 或 https:// 的服务地址。' })
      return null
    }
    wx.setStorageSync('facerecall-server', server)
    return server
  },

  async recognizeAlbum() {
    const server = this.getServer()
    if (!server || this.data.choosing) return
    this.setData({ choosing: true, preview: '', faces: [], status: '正在打开相册…' })
    try {
      const choice = await new Promise((resolve, reject) => wx.chooseMedia({
        count: 1, mediaType: ['image'], sourceType: ['album'], sizeType: ['original', 'compressed'],
        success: resolve, fail: reject,
      }))
      const filePath = choice.tempFiles[0].tempFilePath
      this.setData({ status: '正在识别照片…' })
      const { data, statusCode } = await new Promise((resolve, reject) => wx.uploadFile({
        url: `${server}/api/analyze`, filePath, name: 'file', timeout: 20000, success: resolve, fail: reject,
      }))
      const result = JSON.parse(data)
      if (statusCode !== 200) throw new Error(result.detail || '照片识别失败。')
      const faces = result.faces.map((face, index) => {
        const [x, y, w, h] = face.box.map(value => value * 100)
        return { id: face.id, number: index + 1, label: faceLabel(face), style: `left:${x}%;top:${y}%;width:${w}%;height:${h}%` }
      })
      this.setData({ preview: result.preview, faces, status: faces.length ? `找到 ${faces.length} 张人脸` : '照片里没有找到人脸。' })
    } catch (error) {
      const cancelled = error.errMsg?.includes('cancel')
      this.setData({ status: cancelled ? '已取消选图。' : error.message || '无法识别照片，请检查网络或服务地址。' })
    } finally {
      this.setData({ choosing: false })
    }
  },

  startScan() {
    const server = this.getServer()
    if (!server || this.data.choosing) return
    this.endpoint = `${server}/api/scan`
    this.scanToken = {}
    this.nextFrame = 0
    this.previous = null
    this.setData({ scanning: true, label: '', preview: '', faces: [], status: '正在打开相机…' })
  },

  cameraReady() {
    const token = this.scanToken
    if (!token || this.listener) return
    this.createSelectorQuery().select('#encoder').node().exec(result => {
      if (this.scanToken !== token) return
      const canvas = result[0]?.node
      if (!canvas) {
        this.stopScan('无法初始化画面编码。')
        return
      }
      try {
        this.listener = wx.createCameraContext().onCameraFrame(frame => this.handleFrame(frame, canvas, token))
        this.listener.start({ fail: () => { if (this.scanToken === token) this.stopScan('无法读取预览帧。') } })
        this.setData({ status: '请把人脸移到画面中央。' })
      } catch {
        this.stopScan('当前微信版本无法读取相机预览帧。')
      }
    })
  },

  async handleFrame(frame, canvas, token) {
    const began = Date.now()
    if (this.scanToken !== token || this.pending || began < this.nextFrame) return
    this.pending = true
    this.nextFrame = began + SAMPLE_INTERVAL
    const expire = setTimeout(() => {
      if (this.scanToken === token) this.setData({ label: '' })
    }, 1500)
    let filePath
    try {
      canvas.width = frame.width
      canvas.height = frame.height
      const context = canvas.getContext('2d')
      const image = context.createImageData(frame.width, frame.height)
      image.data.set(new Uint8ClampedArray(frame.data))
      context.putImageData(image, 0, 0)
      filePath = await new Promise((resolve, reject) => wx.canvasToTempFilePath({
        canvas, fileType: 'jpg', quality: 0.8, success: result => resolve(result.tempFilePath), fail: reject,
      }))
      if (this.scanToken !== token) return
      const result = await new Promise((resolve, reject) => {
        this.upload = wx.uploadFile({
          url: this.endpoint, filePath, name: 'file', timeout: 5000, success: resolve, fail: reject,
        })
      })
      if (this.scanToken !== token) return
      if (result.statusCode !== 200) throw new Error('Frame request failed')
      const face = centerFace(JSON.parse(result.data).faces)
      const label = face?.name && sameFace(this.previous, face)
        ? [face.name, face.position].filter(Boolean).join(' - ') : ''
      this.previous = face
      const description = label || (face?.name ? '正在确认' : face ? '未识别' : '请把人脸移到画面中央')
      this.setData({ label, status: `${description} · ${Date.now() - began} ms` })
    } catch {
      if (this.scanToken === token) {
        this.previous = null
        this.setData({ label: '', status: '识别服务暂不可用，请检查网络或服务地址。' })
      }
    } finally {
      clearTimeout(expire)
      if (filePath) wx.getFileSystemManager().unlink({ filePath, fail() {} })
      this.pending = false
      this.upload = null
    }
  },

  stopScan(message) {
    this.scanToken = null
    this.listener?.stop()
    this.listener = null
    this.upload?.abort()
    this.setData({ scanning: false, label: '', status: typeof message === 'string' ? message : '已停止识别。' })
  },

  cameraError() { this.stopScan('相机无法使用，请检查权限。') },
  onHide() { if (this.scanToken) this.stopScan() },
  onUnload() { if (this.scanToken) this.stopScan() },
})
