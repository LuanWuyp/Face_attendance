"""
Flask Web Server - Hệ Thống Điểm Danh Khuôn Mặt
"""

from flask import Flask, render_template, request, jsonify, send_file, Response
import cv2
import numpy as np
import base64
import os
import io
from datetime import datetime, date

from face_engine import FaceEngine
from database import Database

# ===================== CONFIG =====================
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "attendance.db")
STUDENT_CSV = os.path.join(BASE_DIR, "StudentDetails", "StudentDetails.csv")
EXPORT_DIR = os.path.join(BASE_DIR, "Exports")

os.makedirs(EXPORT_DIR, exist_ok=True)

# ===================== INIT =====================
app = Flask(__name__,
            template_folder=os.path.join(BASE_DIR, "templates"),
            static_folder=os.path.join(BASE_DIR, "static"))

db = Database(DB_PATH)
engine = FaceEngine(BASE_DIR)

# Migrate du lieu CSV cu neu database trong
if db.get_student_count() == 0:
    migrated = db.migrate_from_csv(STUDENT_CSV)
    if migrated > 0:
        print(f"[OK] Da import {migrated} sinh vien tu CSV cu")

# ===================== PAGES =====================

@app.route('/')
def index():
    """Trang Dashboard."""
    total_students = db.get_student_count()
    attendance_today = db.get_attendance_count_today()
    students = db.get_all_students()
    recent = db.get_attendance_today()
    return render_template('index.html',
                           total_students=total_students,
                           attendance_today=attendance_today,
                           not_attended=total_students - attendance_today,
                           students=students,
                           recent_attendance=recent)


@app.route('/register')
def register_page():
    """Trang đăng ký khuôn mặt."""
    students = db.get_all_students()
    return render_template('register.html', students=students)


@app.route('/attendance')
def attendance_page():
    """Trang điểm danh."""
    today_records = db.get_attendance_today()
    return render_template('attendance.html', today_records=today_records)


@app.route('/records')
def records_page():
    """Trang lịch sử điểm danh."""
    available_dates = db.get_available_dates()
    return render_template('records.html', available_dates=available_dates)


# ===================== API =====================

def decode_base64_image(data_url):
    """Decode base64 image từ canvas."""
    try:
        if ',' in data_url:
            data_url = data_url.split(',')[1]
        img_bytes = base64.b64decode(data_url)
        nparr = np.frombuffer(img_bytes, np.uint8)
        image = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
        return image
    except Exception as e:
        print(f"Lỗi decode image: {e}")
        return None


@app.route('/api/register', methods=['POST'])
def api_register():
    """API đăng ký sinh viên mới."""
    try:
        data = request.json
        student_id = data.get('student_id', '').strip()
        name = data.get('name', '').strip()

        if not student_id or not name:
            return jsonify({"success": False, "message": "Vui lòng nhập đầy đủ ID và Tên"}), 400

        # Kiểm tra trùng student_id
        existing_students = db.get_all_students()
        for s in existing_students:
            if s['student_id'].lower() == student_id.lower():
                return jsonify({
                    "success": False,
                    "message": f"Mã SV '{student_id}' đã được đăng ký bởi {s['name']}. Vui lòng dùng mã khác."
                }), 400

        serial = db.get_next_serial()
        db.add_student(serial, student_id, name)

        # Cập nhật CSV để tương thích (không để lỗi CSV ảnh hưởng đăng ký)
        try:
            os.makedirs(os.path.dirname(STUDENT_CSV), exist_ok=True)
            db.update_student_csv(STUDENT_CSV)
        except Exception as e:
            print(f"[WARN] Không thể cập nhật CSV: {e}")

        return jsonify({
            "success": True,
            "message": f"Đã đăng ký: {name} (ID: {student_id})",
            "serial": serial,
            "student_id": student_id,
            "name": name
        })
    except Exception as e:
        print(f"[ERROR] Lỗi đăng ký: {e}")
        return jsonify({"success": False, "message": f"Lỗi server: {str(e)}"}), 500


@app.route('/api/capture-frame', methods=['POST'])
def api_capture_frame():
    """API nhận frame camera để thu thập mẫu khuôn mặt."""
    data = request.json
    image_data = data.get('image')
    student_id = data.get('student_id', '').strip()
    name = data.get('name', '').strip()
    serial = data.get('serial')

    if not image_data or not student_id or not name or not serial:
        return jsonify({"success": False, "message": "Thiếu dữ liệu"}), 400

    image = decode_base64_image(image_data)
    if image is None:
        return jsonify({"success": False, "message": "Không thể đọc ảnh"}), 400

    success, count, message = engine.collect_sample(image, student_id, name, serial)

    return jsonify({
        "success": success,
        "count": count,
        "message": message,
        "target": 100
    })


@app.route('/api/train', methods=['POST'])
def api_train():
    """API huấn luyện model."""
    success, message = engine.train_model()
    return jsonify({"success": success, "message": message})


@app.route('/api/attendance/camera-frame', methods=['POST'])
def api_attendance_camera():
    """API nhận frame camera để nhận dạng và điểm danh."""
    data = request.json
    image_data = data.get('image')
    att_type = data.get('type', 'check_in')  # 'check_in' hoặc 'check_out'

    if not image_data:
        return jsonify({"success": False, "message": "Thiếu ảnh"}), 400

    image = decode_base64_image(image_data)
    if image is None:
        return jsonify({"success": False, "message": "Không thể đọc ảnh"}), 400

    students_dict = db.get_students_dict()
    results = engine.process_frame(image, students_dict)

    # Ghi điểm danh cho những người được nhận dạng
    attendance_results = []
    for r in results:
        if r['is_known'] and not r['is_spoofed']:
            success, msg, record = db.record_attendance(
                r['serial'], r['student_id'], r['name'],
                att_type, r['is_spoofed']
            )
            attendance_results.append({
                "name": r['name'],
                "student_id": r['student_id'],
                "success": success,
                "message": msg,
                "is_new": success
            })

    return jsonify({
        "success": True,
        "faces": results,
        "attendance": attendance_results,
        "face_count": len(results)
    })


@app.route('/api/attendance/upload', methods=['POST'])
def api_attendance_upload():
    """API upload ảnh để điểm danh."""
    if 'image' not in request.files:
        return jsonify({"success": False, "message": "Không có file ảnh"}), 400

    file = request.files['image']
    att_type = request.form.get('type', 'check_in')

    # Đọc ảnh từ file upload
    img_bytes = file.read()
    nparr = np.frombuffer(img_bytes, np.uint8)
    image = cv2.imdecode(nparr, cv2.IMREAD_COLOR)

    if image is None:
        return jsonify({"success": False, "message": "Không thể đọc file ảnh"}), 400

    students_dict = db.get_students_dict()
    results = engine.process_frame(image, students_dict)

    # Ghi điểm danh
    attendance_results = []
    for r in results:
        if r['is_known']:
            success, msg, record = db.record_attendance(
                r['serial'], r['student_id'], r['name'],
                att_type, r['is_spoofed']
            )
            attendance_results.append({
                "name": r['name'],
                "student_id": r['student_id'],
                "success": success,
                "message": msg,
                "is_spoofed": r['is_spoofed'],
                "spoof_reason": r['spoof_reason']
            })

    # Tạo ảnh kết quả với bounding boxes
    result_image = draw_results_on_image(image, results)
    _, buffer = cv2.imencode('.jpg', result_image)
    result_b64 = base64.b64encode(buffer).decode('utf-8')

    return jsonify({
        "success": True,
        "faces": results,
        "attendance": attendance_results,
        "face_count": len(results),
        "result_image": f"data:image/jpeg;base64,{result_b64}"
    })


def draw_results_on_image(image, results):
    """Vẽ bounding boxes và labels lên ảnh."""
    img = image.copy()
    for r in results:
        x, y, w, h = r['bbox']

        if r['is_spoofed']:
            color = (0, 165, 255)  # Cam - giả mạo
            label = f"GIA MAO: {r['name']}"
        elif r['is_known']:
            color = (0, 255, 0)  # Xanh lá - nhận dạng đúng
            label = f"{r['name']} ({r['confidence']:.0f})"
        else:
            color = (0, 0, 255)  # Đỏ - người lạ
            label = "NGUOI LA"

        cv2.rectangle(img, (x, y), (x + w, y + h), color, 3)

        # Background cho text
        (tw, th), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.7, 2)
        cv2.rectangle(img, (x, y - th - 10), (x + tw, y), color, -1)
        cv2.putText(img, label, (x, y - 5), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2)

    return img


@app.route('/api/attendance/today')
def api_attendance_today():
    """API lấy danh sách điểm danh hôm nay."""
    records = db.get_attendance_today()
    return jsonify({"success": True, "records": records})


@app.route('/api/records')
def api_records():
    """API lấy records theo ngày."""
    date_str = request.args.get('date', date.today().strftime('%Y-%m-%d'))
    records = db.get_attendance_by_date(date_str)
    return jsonify({"success": True, "records": records, "date": date_str})


@app.route('/api/attendance/export')
def api_export_excel():
    """API xuất file Excel."""
    date_str = request.args.get('date', date.today().strftime('%Y-%m-%d'))
    filename = f"Diem_danh_{date_str}.xlsx"
    filepath = os.path.join(EXPORT_DIR, filename)

    success, message = db.export_excel(date_str, filepath)

    if success:
        return send_file(filepath, as_attachment=True, download_name=filename)
    else:
        return jsonify({"success": False, "message": message}), 500


@app.route('/api/students')
def api_students():
    """API lấy danh sách sinh viên."""
    students = db.get_all_students()
    return jsonify({"success": True, "students": students})


@app.route('/api/sample-count')
def api_sample_count():
    """API đếm số ảnh mẫu."""
    name = request.args.get('name', '')
    serial = request.args.get('serial', 0, type=int)
    student_id = request.args.get('student_id', '')
    count = engine.get_sample_count(name, serial, student_id)
    return jsonify({"count": count})


# ===================== MAIN =====================

if __name__ == '__main__':
    print("=" * 60)
    print("  HE THONG DIEM DANH KHUON MAT")
    print(f"  Ngay: {datetime.now().strftime('%d-%m-%Y %H:%M:%S')}")
    print(f"  Tong sinh vien: {db.get_student_count()}")
    print(f"  Diem danh hom nay: {db.get_attendance_count_today()}")
    print(f"  Truy cap: http://localhost:5000")
    print("=" * 60)
    app.run(debug=True, host='0.0.0.0', port=5000)
