# Nudity Scanner

**Local AI-powered image moderation** — detect NSFW / nudity content in images using two independent deep-learning models, **OpenNSFW2** and **NudeNet**. Everything runs 100% offline on your machine — no image is ever uploaded to a third-party API.

## Features

- **Dual-model detection** — a global NSFW probability score (OpenNSFW2) combined with fine-grained body-part detection (NudeNet)
- **Risk classification** — detections grouped into `HIGH RISK`, `MODERATE`, and `OTHER` categories
- **Three-level final decision** — `REJECT`, `MANUAL REVIEW`, or `POSSIBLY SAFE`
- **Detailed report** — confidence percentage and bounding box for every detection
- **Configurable thresholds** — tune sensitivity directly in `scan.py`
- **Fully local & private** — no cloud, no external requests, no data leaves your machine

## How It Works

| Model | Purpose |
| --- | --- |
| **OpenNSFW2** | Predicts an overall NSFW probability (0–100%) for the whole image |
| **NudeNet** | Detects individual body parts and returns a label + confidence score for each |

The script combines both signals: NudeNet's exposed-body-part detections are treated as high-risk, covered/partial detections as moderate-risk, and OpenNSFW2 acts as an independent second opinion.

### Decision Logic

| Decision | Condition |
| --- | --- |
| `REJECT` — NSFW / nudity detected | Any high-risk label ≥ 65% **or** NSFW score ≥ 85% |
| `MANUAL REVIEW` — possible NSFW content | Any high-risk/moderate label present **or** NSFW score ≥ 50% |
| `POSSIBLY SAFE` — no strong nudity signal | None of the above |

## Requirements

- Python 3.10+ (tested on Python 3.13)
- pip

## Installation

```bash
# 1. Clone the repository
git clone https://github.com/sumuhridoy2002/nudity-scanner.git
cd nudity-scanner

# 2. Create and activate a virtual environment
python -m venv venv
venv\Scripts\activate          # Windows
# source venv/bin/activate     # Linux / macOS

# 3. Install dependencies
pip install -r requirements.txt
```

> The first run downloads the model weights automatically, so an internet connection is needed only once. After that, scanning works fully offline.

## Usage

1. Place the image you want to scan next to `scan.py` and name it `image.jpg` (or change `IMAGE_PATH` in `scan.py`).
2. Run the scanner:

```bash
python scan.py
```

### Batch Testing

To scan a whole folder of images (e.g. your own test set):

```bash
python batch_scan.py <folder>
python batch_scan.py <folder> --csv results.csv
```

This prints one line per image (NSFW score, high/moderate detection counts, status), a summary at the end, and optionally writes a CSV report.

### Sample Output

```text
=======================================================
          LOCAL AI IMAGE MODERATION
=======================================================
Image: image.jpg

[OK] NudeNet loaded
[OK] OpenNSFW2 completed
[OK] NudeNet completed

=======================================================
                  SCAN RESULTS
=======================================================
[MODEL 1] OpenNSFW2
NSFW Probability : 2.31%
SFW Probability  : 97.69%

[MODEL 2] NudeNet
Total detections : 3
High-risk labels : 0
Moderate labels  : 1
...
Decision : NO STRONG NUDITY SIGNAL
Status   : POSSIBLY SAFE
```

## Configuration

Thresholds can be adjusted at the top of `scan.py`:

| Variable | Default | Meaning |
| --- | --- | --- |
| `NSFW_REJECT_THRESHOLD` | `0.85` | OpenNSFW2 score that triggers automatic rejection |
| `NSFW_REVIEW_THRESHOLD` | `0.50` | OpenNSFW2 score that triggers manual review |
| `NUDE_REJECT_THRESHOLD` | `0.65` | Body-part confidence that triggers automatic rejection |
| `NUDE_REVIEW_THRESHOLD` | `0.40` | Body-part confidence that triggers manual review |

## Project Structure

```text
nudity-scanner/
├── scan.py            # Main scanner — model loading, scoring, decision logic
├── batch_scan.py      # Batch-scans a folder of images (testing tool)
├── requirements.txt   # Python dependencies
└── README.md
```

## Disclaimer

This tool is meant to **assist** manual content moderation, not replace it. AI models can produce false positives and false negatives, so borderline results should always be reviewed by a human. Use responsibly and only on images you have the right to process.
