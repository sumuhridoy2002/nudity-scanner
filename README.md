# Nudity Scanner API

**Local AI image moderation microservice.** Any project — PHP, Laravel, Node.js, or a browser frontend — can upload an image to the API and get back exactly one of three verdicts: `safe`, `manual_review`, or `reject`. Detection runs 100% offline using two models (**OpenNSFW2** + **NudeNet**); the image never leaves your server.

## Features

- **One endpoint, three statuses** — `safe` / `manual_review` / `reject`
- **Fast inference** — batched model calls (~0.1–0.3 s/image instead of 15–40 s)
- **Batch scanning** — scan up to 20 images in a single request
- **Dual-model detection** — global NSFW score (OpenNSFW2) + body-part detection (NudeNet)
- **Language agnostic** — plain HTTP + JSON, works from any stack
- **Open CORS** — callable directly from browser apps
- **Private by design** — no cloud services, no external API calls
- **Safe uploads** — 10 MB limit per image, strict image validation, temp files cleaned up automatically

## Requirements

- Python 3.10+ (tested on Python 3.13)
- pip

## Installation

```bash
git clone https://github.com/sumuhridoy2002/nudity-scanner.git
cd nudity-scanner

python -m venv venv
venv\Scripts\activate          # Windows
# source venv/bin/activate     # Linux / macOS

pip install -r requirements.txt
```

## Run

```bash
uvicorn app:app --host 0.0.0.0 --port 8000
```

| URL | Purpose |
| --- | --- |
| `http://localhost:8000/scan` | Single image scan (POST) |
| `http://localhost:8000/scan/batch` | Batch scan, up to 20 images (POST) |

> Startup loads both models (roughly 30–60 s depending on hardware). The very first run downloads model weights once; after that the service works fully offline.

## API Reference

### `POST /scan`

Send the image as `multipart/form-data` with field name `file`.

```bash
curl -X POST http://localhost:8000/scan -F "file=@photo.jpg"
```

**Success response** (HTTP 200):

```json
{
  "status": "manual_review",
  "decision": "POSSIBLE NSFW CONTENT",
  "nsfw_score": 0.4068,
  "high_risk": [],
  "moderate": [
    { "label": "FEMALE_BREAST_COVERED", "score": 0.71, "box": [120, 80, 200, 160] }
  ],
  "detections": [
    { "label": "FEMALE_BREAST_COVERED", "score": 0.71, "box": [120, 80, 200, 160] }
  ]
}
```

### Status values

| `status` | Meaning |
| --- | --- |
| `safe` | No strong nudity signal detected |
| `manual_review` | Possible NSFW content — a human should check it |
| `reject` | NSFW / nudity detected with high confidence |

### Error responses

| Code | Reason |
| --- | --- |
| `400` | File is not an image, or the upload is empty |
| `413` | Image larger than 10 MB, or more than 20 files in a batch |
| `500` | Model/detection failure |

### `POST /scan/batch`

Scan up to 20 images in one request (`multipart/form-data`, repeat the field name `files`). All images go through the NSFW model in a **single batched prediction**, so an album of 10 images is scanned in roughly 1–2 seconds instead of taking minutes with per-image calls.

```bash
curl -X POST http://localhost:8000/scan/batch \
  -F "files=@photo1.jpg" -F "files=@photo2.jpg" -F "files=@photo3.jpg"
```

**Success response** (HTTP 200):

```json
{
  "count": 3,
  "results": [
    {
      "filename": "photo1.jpg",
      "status": "safe",
      "decision": "NO STRONG NUDITY SIGNAL",
      "nsfw_score": 0.0046,
      "high_risk": [],
      "moderate": [],
      "detections": []
    },
    {
      "filename": "photo2.jpg",
      "status": "manual_review",
      "decision": "POSSIBLE NSFW CONTENT",
      "nsfw_score": 0.4068,
      "high_risk": [],
      "moderate": [
        { "label": "BELLY_EXPOSED", "score": 0.6637, "box": [176, 150, 56, 56] }
      ],
      "detections": []
    }
  ]
}
```

Each entry uses exactly the same three statuses as `/scan`: `safe`, `manual_review`, `reject`. If any file is invalid or too large, the whole request fails with `400`/`413` naming the offending file.

## Usage from PHP / Laravel

### PHP (cURL)

```php
$ch = curl_init('http://localhost:8000/scan');
curl_setopt_array($ch, [
    CURLOPT_POST           => true,
    CURLOPT_POSTFIELDS     => ['file' => new CURLFile('/path/photo.jpg', 'image/jpeg', 'photo.jpg')],
    CURLOPT_RETURNTRANSFER => true,
]);

$result = json_decode(curl_exec($ch), true);
curl_close($ch);

switch ($result['status']) {
    case 'reject':        // block the upload
    case 'manual_review': // hold for human review
    case 'safe':          // allow
}
```

### Laravel (HTTP client)

```php
use Illuminate\Support\Facades\Http;

$response = Http::attach('file', file_get_contents($path), 'photo.jpg')
    ->post('http://localhost:8000/scan');

$status = $response->json('status'); // "safe" | "manual_review" | "reject"
```

Batch (multiple images in one request):

```php
$request = Http::asMultipart();
foreach ($paths as $path) {
    $request = $request->attach('files', file_get_contents($path), basename($path));
}
$results = $request->post('http://localhost:8000/scan/batch')->json('results');
```

## Configuration

Thresholds live at the top of `app.py`:

| Variable | Default | Meaning |
| --- | --- | --- |
| `NSFW_REJECT_THRESHOLD` | `0.85` | OpenNSFW2 score that triggers `reject` |
| `NSFW_REVIEW_THRESHOLD` | `0.50` | OpenNSFW2 score that triggers `manual_review` |
| `NUDE_REJECT_THRESHOLD` | `0.65` | Body-part confidence that triggers `reject` |
| `NUDE_REVIEW_THRESHOLD` | `0.40` | Body-part confidence that triggers `manual_review` |

## How It Works

| Model | Purpose |
| --- | --- |
| **OpenNSFW2** | Predicts an overall NSFW probability (0–100%) for the whole image |
| **NudeNet** | Detects individual body parts and returns label + confidence + bounding box |

Both signals are combined: exposed body parts are high-risk, covered/partial detections are moderate-risk, and OpenNSFW2 acts as an independent second opinion. The combination maps to exactly one of the three API statuses.

## Project Structure

```text
nudity-scanner/
├── app.py             # FastAPI microservice — models, decision logic, endpoint
├── requirements.txt   # Python dependencies
└── README.md
```

## Disclaimer

This service is meant to **assist** content moderation, not replace it. AI models can produce false positives and false negatives, so `manual_review` results should always be checked by a human. Use responsibly and only on images you have the right to process.
