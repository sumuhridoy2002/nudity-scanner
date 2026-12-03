# Deploy nudity-scanner on aaPanel VPS

Target: run the FastAPI service on the **same VPS** as ClassFollow, on loopback only.

> These `deploy/` files are new locally. Commit and push them to GitHub, or upload them to the VPS with aaPanel File Manager, before running the install script.

## 0. Before you start

- VPS: x86_64 Linux, **2 GB+ RAM** (4 GB recommended), **4 GB+ free disk**.
- Python **3.10+** (3.12 recommended).
- aaPanel installed.
- The service must listen on `127.0.0.1:8000`; **never expose port 8000 publicly**.
- This guide uses systemd (recommended). The aaPanel Python Project GUI works too, but do not create a public domain/reverse proxy for this service.

Check the VPS:

```bash
uname -m          # must be x86_64
free -h
df -h
python3 --version
```

If Python is below 3.10, install Python 3.12 from **aaPanel -> App Store -> Python Manager**, then use `PYTHON_BIN=...` in the install step.

## 1. Clone the latest code

```bash
cd /www/wwwroot
git clone https://github.com/sumuhridoy2002/nudity-scanner.git
cd nudity-scanner
git log -1 --oneline
grep -n "scan/batch" app.py
```

The latest commit must contain `/scan/batch` and `predict_nsfw_scores`. If the repo is private, configure a deploy key or use a token.

## 2. Install OS packages

Ubuntu / Debian:

```bash
apt update
apt install -y python3 python3-venv python3-pip build-essential \
  libgl1 libglib2.0-0 libgomp1 git curl
```

CentOS / AlmaLinux:

```bash
dnf install -y python3 python3-devel gcc gcc-c++ mesa-libGL glib2 libgomp git curl
setsebool -P httpd_can_network_connect 1 || true
```

On CentOS 7 use `yum` instead of `dnf`.

`libgl1` / `mesa-libGL` is needed because `opennsfw2` installs `opencv-python`; `libgomp1` is needed by TensorFlow.

## 3. Install and start the service

```bash
cd /www/wwwroot/nudity-scanner
bash deploy/install.sh
```

If Python is not the default `python3` (aaPanel Python Manager):

```bash
PYTHON_BIN=/www/server/python_manager/versions/3.12.x/bin/python3 bash deploy/install.sh
```

The script:

1. creates `venv`
2. installs `requirements.txt`
3. downloads the OpenNSFW2 weights to `.opennsfw2/weights/`
4. installs and starts `nudity-scanner.service`
5. health-checks `/scan` for up to 120 seconds

If the aaPanel web user is not `www`, edit `User` and `Group` in `deploy/nudity-scanner.service` before running the installer.

## 4. Verify

```bash
systemctl status nudity-scanner
journalctl -u nudity-scanner -n 80 --no-pager
ss -lntp | grep 8000
```

Expected: `127.0.0.1:8000`, **not** `0.0.0.0:8000`.

```bash
curl -s -X POST http://127.0.0.1:8000/scan \
  -F "file=@/tmp/nudity_health.jpg"

curl -s -X POST http://127.0.0.1:8000/scan/batch \
  -F "files=@/tmp/nudity_health.jpg" \
  -F "files=@/tmp/nudity_health.jpg"
```

Expected: `"status":"safe"`.

## 5. aaPanel firewall / site

- **Security -> Firewall:** do **not** open port `8000`.
- Do **not** create a website or reverse proxy for this service.
- Only `80`, `443` and SSH should be public.
- Confirm from outside: `curl http://VPS_IP:8000/scan` must fail.

## 6. aaPanel Python Project (alternative)

If you prefer the GUI:

- App Store -> Python Manager -> install Python 3.12.
- Create a project with path `/www/wwwroot/nudity-scanner`, Python 3.12.
- Start command:
  `/www/wwwroot/nudity-scanner/venv/bin/uvicorn app:app --host 127.0.0.1 --port 8000 --workers 1`
- Do **not** bind a domain or create a reverse proxy.
- systemd is preferred for predictable restarts and logs.

## 7. ClassFollow PHP side

- aaPanel -> PHP -> Extensions: enable `curl`, `gd`, `exif`, `fileinfo`.
- Upload the changed ClassFollow files (helper, hooks, `assets/init.php`, `PLAN.md`).
- Run `php -l` on every changed PHP file.
- If the service port is not `8000`, add the URL to `Wo_Config`:

```sql
INSERT INTO Wo_Config (name, value)
VALUES ('nudity_scanner_url', 'http://127.0.0.1:3050')
ON DUPLICATE KEY UPDATE value = VALUES(value);
```

- SELinux only:

```bash
setsebool -P httpd_can_network_connect 1
```

- Test: create a post with a safe image, then a blog thumbnail and an inline image.
  - `safe` / `manual_review` -> uploads normally
  - `reject` -> user sees the rejection, no file/DB row

## 8. Offline weights (if GitHub download fails)

The local Windows file is:

```
C:\Users\user\.opennsfw2\weights\open_nsfw_weights.h5   (24 MB)
```

Upload it through aaPanel File Manager to:

```
/www/wwwroot/nudity-scanner/.opennsfw2/weights/open_nsfw_weights.h5
```

Then:

```bash
chown -R www:www /www/wwwroot/nudity-scanner/.opennsfw2
systemctl restart nudity-scanner
```

## 9. Update / restart

```bash
cd /www/wwwroot/nudity-scanner
git pull
source venv/bin/activate
pip install -r requirements.txt
systemctl restart nudity-scanner
journalctl -u nudity-scanner -f
```

## 10. Troubleshooting

| Symptom | Fix |
|---|---|
| `ImportError: tf_keras` | `./venv/bin/pip install "opennsfw2[tf-keras]"` |
| `libGL.so.1` | `apt install libgl1 libglib2.0-0` |
| Killed / OOM | Add 2 GB swap; use 2 GB+ RAM; keep `--workers 1` |
| Python below 3.10 | Install 3.12 via aaPanel Python Manager; rerun with `PYTHON_BIN` |
| Port 8000 in use | Run `ss -lntp` and use 3050 if needed; update `nudity_scanner_url` |
| Model download fails | Upload `open_nsfw_weights.h5` manually (section 8) |
| PHP gets `service` error | Run `curl` from the VPS shell; check `php-curl`, SELinux, URL |
| TensorFlow `Illegal instruction` | VPS CPU lacks required instructions; use a newer VPS |
| Slow responses | 1-2 vCPU + batch; do not run multiple workers |
| Service not ready yet | Startup takes 30-120 s; check `journalctl` |
| Scans are skipped (`status=skipped`) | Check PHP `open_basedir` includes `/tmp`; check `upload_tmp_dir` is readable |

### Add swap (1-2 GB VPS)

```bash
fallocate -l 2G /swapfile
chmod 600 /swapfile
mkswap /swapfile
swapon /swapfile
echo '/swapfile none swap sw 0 0' >> /etc/fstab
```

## 11. Security notes

- Bind `127.0.0.1` only; no auth token is used because it is loopback.
- Do not expose `8000` through aaPanel, Nginx or the firewall.
- If PHP runs in a container on another host, use a private network and add a token to the service.
- The service does not store images; temp files are deleted after each scan.

## 12. Quick smoke test from PHP

```php
$ch = curl_init('http://127.0.0.1:8000/scan');
curl_setopt_array($ch, [
    CURLOPT_POST => true,
    CURLOPT_POSTFIELDS => ['file' => new CURLFile('/tmp/nudity_health.jpg')],
    CURLOPT_RETURNTRANSFER => true,
    CURLOPT_TIMEOUT => 15,
]);
$result = json_decode(curl_exec($ch), true);
curl_close($ch);
var_dump($result['status'] ?? 'error');
```

Expected: `string(4) "safe"` (or `manual_review`).
