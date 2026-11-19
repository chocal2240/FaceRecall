from fastapi import FastAPI


app = FastAPI(title="FaceRecall Relay")


@app.get("/healthz")
def health_check() -> dict[str, str]:
    return {"status": "ok"}
