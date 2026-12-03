
import os
os.environ["OPENNSFW2_KERAS"] = "tf-keras"

from pathlib import Path
from nudenet import NudeDetector
import opennsfw2 as n2

IMAGE_PATH = Path(__file__).parent / "image.jpg"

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


def percentage(value):
    return f"{value * 100:.2f}%"


def scan_image(detector, image_path):
    """Run both models on an image and return (nsfw_score, detections)."""
    nsfw_score = float(n2.predict_image(str(image_path)))
    detections = detector.detect(str(image_path))
    return nsfw_score, detections


def classify_detections(detections):
    """Split NudeNet detections into high-risk and moderate-risk lists."""
    high_risk = []
    moderate_risk = []

    for item in detections:
        label = item["class"]
        score = float(item["score"])

        if label in HIGH_RISK_LABELS:
            if score >= NUDE_REVIEW_THRESHOLD:
                high_risk.append(item)

        elif label in MODERATE_LABELS:
            if score >= NUDE_REVIEW_THRESHOLD:
                moderate_risk.append(item)

    return high_risk, moderate_risk


def make_decision(nsfw_score, high_risk, moderate_risk):
    """Return (decision, status) based on both models' signals."""
    if (
        any(float(x["score"]) >= NUDE_REJECT_THRESHOLD for x in high_risk)
        or nsfw_score >= NSFW_REJECT_THRESHOLD
    ):
        return "NSFW / NUDITY DETECTED", "REJECT"

    if (
        high_risk
        or moderate_risk
        or nsfw_score >= NSFW_REVIEW_THRESHOLD
    ):
        return "POSSIBLE NSFW CONTENT", "MANUAL REVIEW"

    return "NO STRONG NUDITY SIGNAL", "POSSIBLY SAFE"


def main():
    print("\n" + "=" * 55)
    print("          LOCAL AI IMAGE MODERATION")
    print("=" * 55)

    if not IMAGE_PATH.exists():
        print(f"\nERROR: Image not found: {IMAGE_PATH}")
        return

    print(f"\nImage: {IMAGE_PATH.name}")
    print("\nInitializing AI models...")

    try:
        detector = NudeDetector()
        print("[OK] NudeNet loaded")
    except Exception as error:
        print(f"[ERROR] NudeNet: {error}")
        return

    try:
        print("[INFO] Running OpenNSFW2...")
        nsfw_score, detections = scan_image(detector, IMAGE_PATH)
        print("[OK] OpenNSFW2 completed")
        print("[OK] NudeNet completed")
    except Exception as error:
        print(f"[ERROR] Model scan failed: {error}")
        return

    high_risk, moderate_risk = classify_detections(detections)

    print("\n" + "=" * 55)
    print("                  SCAN RESULTS")
    print("=" * 55)

    print("\n[MODEL 1] OpenNSFW2")
    print(f"NSFW Probability : {percentage(nsfw_score)}")
    print(f"SFW Probability  : {percentage(1 - nsfw_score)}")

    print("\n[MODEL 2] NudeNet")
    print(f"Total detections : {len(detections)}")
    print(f"High-risk labels : {len(high_risk)}")
    print(f"Moderate labels  : {len(moderate_risk)}")

    print("\n[DETECTION DETAILS]")

    if not detections:
        print("No body-part detections found.")

    for item in sorted(
        detections,
        key=lambda x: float(x["score"]),
        reverse=True
    ):
        label = item["class"]
        score = float(item["score"])
        box = item.get("box", [])

        if label in HIGH_RISK_LABELS:
            category = "HIGH RISK"
        elif label in MODERATE_LABELS:
            category = "MODERATE"
        else:
            category = "OTHER"

        print(
            f"  {label:<30} "
            f"{percentage(score):>9} "
            f"[{category}]"
        )

        if box:
            print(f"      Bounding box: {box}")

    print("\n" + "=" * 55)
    print("                 FINAL DECISION")
    print("=" * 55)

    decision, status = make_decision(nsfw_score, high_risk, moderate_risk)

    print(f"\nDecision : {decision}")
    print(f"Status   : {status}")

    print("\n" + "=" * 55)
    print("             SCAN COMPLETED")
    print("=" * 55)


if __name__ == "__main__":
    main()