import os
import json
from flask import Flask, request, Response
import xml.etree.ElementTree as ET
from google.cloud import pubsub_v1
from datetime import datetime, timezone, timedelta

app = Flask(__name__)

PUBSUB_TOPIC = 'ytb-new-video'
GCP_PROJECT = 'youtube-download-472114'

publisher = pubsub_v1.PublisherClient()

def publish_event(payload: dict):
    if not GCP_PROJECT:
        app.logger.error("[LỖI] Thiếu biến môi trường GCP_PROJECT/GOOGLE_CLOUD_PROJECT")
        return
    topic_path = publisher.topic_path(GCP_PROJECT, PUBSUB_TOPIC)
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    future = publisher.publish(topic_path, data)
    future.result(timeout=10)


def iso_to_standard(iso_str: str) -> str:
    # ... (hàm này giữ nguyên, không thay đổi) ...
    from datetime import datetime, timezone, timedelta
    if iso_str == "N/A" or not iso_str:
        return "N/A"
    try:
        iso_str = iso_str.replace("Z", "+00:00")
        if "." in iso_str:
            date_part, rest = iso_str.split(".")
            micro_and_tz = rest.split("+")
            micro = micro_and_tz[0][:6]
            tz = "+" + micro_and_tz[1] if len(micro_and_tz) > 1 else "+00:00"
            iso_str = f"{date_part}.{micro}{tz}"
        dt = datetime.fromisoformat(iso_str)
        dt = dt.astimezone(timezone(timedelta(hours=7)))
        return dt.strftime("%Y-%m-%d %H:%M:%S")
    except Exception:
        return iso_str


@app.route("/youtube_webhook", methods=["GET", "POST"])
def youtube_webhook():
    if request.method == "GET":
        hub_challenge = request.args.get("hub.challenge", "")
        app.logger.info("[WEBHOOK] Nhận yêu cầu xác thực từ YouTube, trả hub.challenge")
        return Response(hub_challenge, status=200, mimetype="text/plain")

    # === BẮT ĐẦU THAY ĐỔI ===
    # Ghi lại thời điểm chính xác khi Cloud Run nhận được yêu cầu POST
    vn_tz = timezone(timedelta(hours=7))
    received_time = datetime.now(vn_tz).strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
    app.logger.info(f"[WEBHOOK] Đã nhận được yêu cầu POST từ YouTube lúc: {received_time}")
    # === KẾT THÚC THAY ĐỔI ===

    # Xử lý thông báo video mới (POST XML)
    xml_data = request.get_data(as_text=True)
    if not xml_data:
        app.logger.warning("[WEBHOOK] Nhận POST nhưng không có dữ liệu XML")
        return Response("No Data", status=400)

    try:
        root = ET.fromstring(xml_data)
    except Exception as e:
        app.logger.error(f"[LỖI] Không parse được XML: {e}")
        return Response("Bad XML", status=400)

    ns = {
        "atom": "http://www.w3.org/2005/Atom",
        "yt": "http://www.youtube.com/xml/schemas/2015",
    }

    count = 0
    for entry in root.findall("atom:entry", ns):
        try:
            channel_id = entry.find("yt:channelId", ns).text
            video_id = entry.find("yt:videoId", ns).text
            title = entry.find("atom:title", ns).text
            published = entry.find("atom:published", ns)
            updated = entry.find("atom:updated", ns)
            published_time = iso_to_standard(published.text) if published is not None else "N/A"
            updated_time = iso_to_standard(updated.text) if updated is not None else "N/A"

            payload = {
                "channel_id": channel_id,
                "video_id": video_id,
                "title": title,
                "published_time": published_time,
                "updated_time": updated_time,
            }
            publish_event(payload)
            count += 1
        except Exception as e:
            app.logger.error(f"[LỖI] Không đọc được entry XML: {e}")

    app.logger.info(f"[WEBHOOK] Đã xử lý và đẩy {count} sự kiện lên Pub/Sub topic {PUBSUB_TOPIC}")
    return Response("OK", status=200)


@app.get("/")
def health():
    return Response("OK", status=200)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "8080")))