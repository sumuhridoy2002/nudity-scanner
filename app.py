"""Nudity Scanner API — local AI image moderation microservice.

Run:
    uvicorn app:app --host 0.0.0.0 --port 8000

Endpoints:
    GET  /        -> service info
    GET  /health  -> health check
    POST /scan    -> upload an image (multipart field "file"), get a verdict

Every scan returns exactly one of three statuses:
    "safe" | "manual_review" | "reject"
"""

import io
import os

os.environ.setdefault("OPENNSFW2_KERAS", "tf-keras")

import tempfile
from contextlib import asynccontextmanager
from pathlib import Path

import opennsfw2 as n2
import uvicorn
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from nudenet import NudeDetector
from PIL import Image, UnidentifiedImageError

HIGH_RISK_LABELS = {
    "FEMALE_GENITALIA_EXPOSED",
    "MALE_GENITALIA_EXPOSED",
    "FEMALE_BREAST_EXPOSED",
    "ANUS_EXPOSED",
    "BUTTOCKS_EXPOSED",
}

MODERATE_LABELS = {
    "FEMALE_BREAST_COVERED",
    "BUTTOCKS_COVERED",
    "BELLY_EXPOSED",
    "ARMPITS_EXPOSED",
}

NSFW_REJECT_THRESHOLD = 0.85
NSFW_REVIEW_THRESHOLD = 0.50
NUDE_REJECT_THRESHOLD = 0.65
NUDE_REVIEW_THRESHOLD = 0.40

MAX_UPLOAD_BYTES = 10 * 1024 * 1024

STATUS_SAFE = "safe"
STATUS_MANUAL_REVIEW = "manual_review"
STATUS_REJECT = "reject"

models = {}


def _warm_up_nsfw_model():
    """Load the OpenNSFW2 model at startup instead of on the first request."""
    with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as tmp:
        warmup_path = Path(tmp.name)
    try:
        Image.new("RGB", (224, 224), (0, 0, 0)).save(warmup_path, "JPEG")
        n2.predict_image(str(warmup_path))
    finally:
        warmup_path.unlink(missing_ok=True)


@asynccontextmanager
async def lifespan(_app):
    models["nude"] = NudeDetector()
    _warm_up_nsfw_model()
    yield
    models.clear()


app = FastAPI(
    title="Nudity Scanner API",
    description=(
        "Local AI image moderation microservice. "
        "Returns safe / manual_review / reject for every scanned image."
    ),
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


def classify(detections):
    """Split NudeNet detections into high-risk and moderate-risk lists."""
    high_risk = []
    moderate_risk = []

    for item in detections:
        label = item["class"]
        score = float(item["score"])

        if label in HIGH_RISK_LABELS and score >= NUDE_REVIEW_THRESHOLD:
            high_risk.append(item)
        elif label in MODERATE_LABELS and score >= NUDE_REVIEW_THRESHOLD:
            moderate_risk.append(item)

    return high_risk, moderate_risk


def decide(nsfw_score, high_risk, moderate_risk):
    """Return (decision, status) where status is one of the three API values."""
    if (
        any(float(x["score"]) >= NUDE_REJECT_THRESHOLD for x in high_risk)
        or nsfw_score >= NSFW_REJECT_THRESHOLD
    ):
        return "NSFW / NUDITY DETECTED", STATUS_REJECT

    if high_risk or moderate_risk or nsfw_score >= NSFW_REVIEW_THRESHOLD:
        return "POSSIBLE NSFW CONTENT", STATUS_MANUAL_REVIEW

    return "NO STRONG NUDITY SIGNAL", STATUS_SAFE


def summarize(items):
    """Convert raw NudeNet detections into a clean JSON-friendly list."""
    return [
        {
            "label": item["class"],
            "score": round(float(item["score"]), 4),
            "box": [int(v) for v in item.get("box", [])],
        }
        for item in sorted(items, key=lambda x: float(x["score"]), reverse=True)
    ]


@app.get("/")
def root():
    return {
        "service": "Nudity Scanner API",
        "docs": "/docs",
        "scan_endpoint": "POST /scan",
    }


@app.get("/health")
def health():
    return {"status": "ok", "models_loaded": len(models) == 1}


@app.post("/scan")
def scan(file: UploadFile = File(...)):
    data = file.file.read()
    if not data:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="Image too large (max 10 MB).")

    try:
        with Image.open(io.BytesIO(data)) as image:
            image.verify()
    except (UnidentifiedImageError, OSError):
        raise HTTPException(status_code=400, detail="File must be an image.")

    suffix = Path(file.filename or "upload.jpg").suffix or ".jpg"
    tmp_path = None

    try:
        with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
            tmp.write(data)
            tmp_path = Path(tmp.name)

        nsfw_score = float(n2.predict_image(str(tmp_path)))
        detections = models["nude"].detect(str(tmp_path))
    except Exception as error:
        raise HTTPException(status_code=500, detail=f"Scan failed: {error}")
    finally:
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)

    high_risk, moderate_risk = classify(detections)
    decision, status = decide(nsfw_score, high_risk, moderate_risk)

    return {
        "status": status,
        "decision": decision,
        "nsfw_score": round(nsfw_score, 4),
        "high_risk": summarize(high_risk),
        "moderate": summarize(moderate_risk),
        "detections": summarize(detections),
    }


if __name__ == "__main__":
    uvicorn.run("app:app", host="0.0.0.0", port=8000)
