import numpy as np
import pytest

from relay.config import DomainError
from relay.segmentation import region_points, SegmentationExperiment


def face_labels():
    labels = np.zeros((160, 160), np.uint8)
    labels[20:140, 30:130] = 1
    labels[50:58, 48:62] = 4
    labels[50:58, 98:112] = 5
    labels[70:90, 75:85] = 10
    labels[105:115, 60:100] = 12
    return labels


def test_regions_require_complete_parts_and_keep_instances_separate():
    labels = face_labels()
    regions, points = region_points(labels)
    assert len(regions) == len(points) == 1
    assert points[0][0, 0] < points[0][1, 0]
    assert points[0][3, 0] < points[0][4, 0]
    assert len(region_points(np.hstack([labels, labels]))[1]) == 2
    labels[labels == 5] = 1
    assert len(region_points(labels)[0]) == 1
    assert region_points(labels)[1] == []
    assert region_points(np.zeros((128, 128), np.uint8)) == ([], [])


def test_optional_model_missing_is_actionable(settings):
    with pytest.raises(DomainError) as error:
        SegmentationExperiment(settings, None).load()
    assert error.value.code == "experiment_not_ready"


def test_experiment_rejects_invalid_upload_without_gallery_mutation(client):
    before = client.get('/api/people').json()
    response = client.post('/api/experiments/segmentation', files={'file': ('bad.jpg', b'bad', 'image/jpeg')})
    assert response.status_code == 422
    assert response.json()['error']['code'] == 'invalid_image'
    assert client.get('/api/people').json() == before
