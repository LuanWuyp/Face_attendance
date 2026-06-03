"""
Face Recognition Engine
Xử lý nhận dạng khuôn mặt, thu thập mẫu, huấn luyện model, phát hiện giả mạo.
Sử dụng OpenCV LBPH Face Recognizer.
"""

import cv2
import numpy as np
import os
from PIL import Image


class FaceEngine:
    """Engine nhận dạng khuôn mặt chính."""

    def __init__(self, base_dir):
        self.base_dir = base_dir
        self.training_image_dir = os.path.join(base_dir, "TrainingImage")
        self.model_dir = os.path.join(base_dir, "TrainingImageLabel")
        self.model_path = os.path.join(self.model_dir, "Trainner.yml")

        # Tìm file haarcascade
        cascade_path = os.path.join(base_dir, "haarcascade_frontalface_default.xml")

        if not os.path.isfile(cascade_path):
            raise FileNotFoundError(f"Không tìm thấy haarcascade_frontalface_default.xml")

        self.face_cascade = cv2.CascadeClassifier(cascade_path)

        # Eye cascade để xác thực khuôn mặt (lọc false positive)
        eye_cascade_path = os.path.join(base_dir, "haarcascade_eye.xml")
        if not os.path.isfile(eye_cascade_path):
            # Dùng file từ OpenCV nếu không có trong project
            eye_cascade_path = cv2.data.haarcascades + "haarcascade_eye.xml"
        self.eye_cascade = cv2.CascadeClassifier(eye_cascade_path)

        self.recognizer = cv2.face.LBPHFaceRecognizer_create()

        # Load model nếu đã có
        self.model_loaded = False
        if os.path.isfile(self.model_path):
            self.recognizer.read(self.model_path)
            self.model_loaded = True

        # Đảm bảo thư mục tồn tại
        os.makedirs(self.training_image_dir, exist_ok=True)
        os.makedirs(self.model_dir, exist_ok=True)

        # Confidence threshold
        self.confidence_threshold = 77

        # Anti-spoofing thresholds
        self.laplacian_threshold = 50  # Ảnh từ màn hình thường có blur variance thấp
        self.lbp_variance_threshold = 10

    def detect_faces(self, image):
        """
        Phát hiện tất cả khuôn mặt trong ảnh.
        Sử dụng Haar cascade + eye detection để lọc false positive.
        Hỗ trợ phát hiện nhiều người cùng lúc.

        Args:
            image: numpy array (BGR)

        Returns:
            list of (x, y, w, h) bounding boxes
        """
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        # Cải thiện histogram để detect tốt hơn
        gray = cv2.equalizeHist(gray)

        faces = self.face_cascade.detectMultiScale(
            gray,
            scaleFactor=1.1,
            minNeighbors=6,
            minSize=(60, 60),
            flags=cv2.CASCADE_SCALE_IMAGE
        )

        if len(faces) == 0:
            return []

        # Lọc false positive: chỉ giữ vùng có mắt (xác nhận là mặt người thật)
        validated_faces = []
        for (x, y, w, h) in faces:
            face_roi = gray[y:y + h, x:x + w]

            # Kiểm tra tỷ lệ khung hình (mặt người gần vuông)
            aspect_ratio = w / h
            if aspect_ratio < 0.6 or aspect_ratio > 1.6:
                continue

            # Tìm mắt trong vùng khuôn mặt
            eyes = self.eye_cascade.detectMultiScale(
                face_roi,
                scaleFactor=1.1,
                minNeighbors=3,
                minSize=(15, 15),
                maxSize=(w // 2, h // 2)
            )

            # Chỉ chấp nhận nếu phát hiện ít nhất 1 mắt
            if len(eyes) >= 1:
                validated_faces.append([x, y, w, h])

        return validated_faces

    def recognize_face(self, gray_face):
        """
        Nhận dạng 1 khuôn mặt.

        Args:
            gray_face: numpy array grayscale của khuôn mặt đã crop

        Returns:
            (serial_id, confidence) hoặc (None, None) nếu không nhận dạng được
        """
        if not self.model_loaded:
            return None, None

        try:
            # Resize về kích thước chuẩn
            face_resized = cv2.resize(gray_face, (200, 200))
            serial_id, confidence = self.recognizer.predict(face_resized)

            if confidence < self.confidence_threshold:
                return serial_id, confidence
            else:
                return None, confidence
        except Exception as e:
            print(f"Lỗi nhận dạng: {e}")
            return None, None

    def is_spoofed(self, face_image):
        """
        Kiểm tra xem khuôn mặt có phải từ ảnh chụp màn hình/điện thoại không.
        Sử dụng phân tích Laplacian variance và LBP texture.

        Args:
            face_image: numpy array (BGR hoặc grayscale) của khuôn mặt đã crop

        Returns:
            (is_fake: bool, score: float, reason: str)
        """
        if len(face_image.shape) == 3:
            gray = cv2.cvtColor(face_image, cv2.COLOR_BGR2GRAY)
        else:
            gray = face_image.copy()

        # Resize để chuẩn hóa
        gray = cv2.resize(gray, (200, 200))

        # --- Phương pháp 1: Laplacian Variance ---
        # Ảnh thật từ camera có nhiều chi tiết (variance cao)
        # Ảnh từ màn hình có thể bị moire pattern hoặc quá mượt
        laplacian = cv2.Laplacian(gray, cv2.CV_64F)
        lap_var = laplacian.var()

        # --- Phương pháp 2: Phân tích frequency domain ---
        # Ảnh từ màn hình thường thiếu high-frequency details
        f_transform = np.fft.fft2(gray)
        f_shift = np.fft.fftshift(f_transform)
        magnitude = 20 * np.log(np.abs(f_shift) + 1)

        # Tính tỷ lệ high-frequency vs low-frequency
        rows, cols = gray.shape
        crow, ccol = rows // 2, cols // 2
        radius = min(rows, cols) // 8

        # High frequency (bên ngoài vùng trung tâm)
        mask_high = np.ones((rows, cols), dtype=bool)
        mask_high[crow - radius:crow + radius, ccol - radius:ccol + radius] = False
        high_freq_energy = np.mean(magnitude[mask_high])

        # Low frequency (vùng trung tâm)
        mask_low = ~mask_high
        low_freq_energy = np.mean(magnitude[mask_low])

        freq_ratio = high_freq_energy / (low_freq_energy + 1e-6)

        # --- Phương pháp 3: Phân tích texture qua LBP ---
        # Tính LBP thủ công
        lbp_variance = self._compute_lbp_variance(gray)

        # --- Quyết định ---
        spoof_score = 0
        reasons = []

        # Ảnh từ màn hình thường có laplacian variance rất cao (moiré) hoặc rất thấp (blur)
        if lap_var < self.laplacian_threshold:
            spoof_score += 0.4
            reasons.append(f"Blur thấp (lap_var={lap_var:.1f})")

        if freq_ratio < 0.35:
            spoof_score += 0.3
            reasons.append(f"Thiếu chi tiết (freq={freq_ratio:.3f})")

        if lbp_variance < self.lbp_variance_threshold:
            spoof_score += 0.3
            reasons.append(f"Texture đơn giản (lbp={lbp_variance:.1f})")

        is_fake = spoof_score >= 0.5
        reason = "; ".join(reasons) if reasons else "OK"

        return is_fake, spoof_score, reason

    def _compute_lbp_variance(self, gray):
        """Tính LBP variance cho phân tích texture."""
        rows, cols = gray.shape
        lbp = np.zeros_like(gray, dtype=np.uint8)

        for i in range(1, rows - 1):
            for j in range(1, cols - 1):
                center = gray[i, j]
                code = 0
                code |= (gray[i - 1, j - 1] >= center) << 7
                code |= (gray[i - 1, j] >= center) << 6
                code |= (gray[i - 1, j + 1] >= center) << 5
                code |= (gray[i, j + 1] >= center) << 4
                code |= (gray[i + 1, j + 1] >= center) << 3
                code |= (gray[i + 1, j] >= center) << 2
                code |= (gray[i + 1, j - 1] >= center) << 1
                code |= (gray[i, j - 1] >= center) << 0
                lbp[i, j] = code

        return float(np.var(lbp))

    def collect_sample(self, image, person_id, person_name, serial):
        """
        Thu thập 1 ảnh mẫu khuôn mặt từ frame camera.

        Args:
            image: numpy array (BGR)
            person_id: ID người
            person_name: Tên người
            serial: Serial number

        Returns:
            (success: bool, count: int, message: str)
            count = số ảnh đã chụp được từ frame này
        """
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        faces = self.detect_faces(image)

        if len(faces) == 0:
            return False, 0, "Không phát hiện khuôn mặt"

        # Đếm số ảnh đã có cho người này
        existing = [f for f in os.listdir(self.training_image_dir)
                    if f.startswith(f"{person_name}.{serial}.{person_id}.")]
        sample_num = len(existing)

        collected = 0
        for (x, y, w, h) in faces:
            sample_num += 1
            filename = f"{person_name}.{serial}.{person_id}.{sample_num}.jpg"
            filepath = os.path.join(self.training_image_dir, filename)
            cv2.imwrite(filepath, gray[y:y + h, x:x + w])
            collected += 1
            # Chỉ lưu khuôn mặt đầu tiên khi thu thập mẫu
            break

        return True, sample_num, f"Đã chụp {sample_num} ảnh mẫu"

    def get_sample_count(self, person_name, serial, person_id):
        """Đếm số ảnh mẫu đã thu thập cho 1 người."""
        if not os.path.exists(self.training_image_dir):
            return 0
        count = len([f for f in os.listdir(self.training_image_dir)
                     if f.startswith(f"{person_name}.{serial}.{person_id}.")])
        return count

    def train_model(self):
        """
        Huấn luyện LBPH model từ tất cả ảnh mẫu.

        Returns:
            (success: bool, message: str)
        """
        faces, ids = self._get_images_and_labels()

        if len(faces) == 0:
            return False, "Không có ảnh mẫu nào. Vui lòng thu thập mẫu trước!"

        try:
            self.recognizer = cv2.face.LBPHFaceRecognizer_create()
            self.recognizer.train(faces, np.array(ids))
            self.recognizer.save(self.model_path)
            self.model_loaded = True
            return True, f"Huấn luyện thành công! ({len(faces)} ảnh, {len(set(ids))} người)"
        except Exception as e:
            return False, f"Lỗi huấn luyện: {str(e)}"

    def _get_images_and_labels(self):
        """Load tất cả ảnh mẫu và labels."""
        faces = []
        ids = []

        if not os.path.exists(self.training_image_dir):
            return faces, ids

        for filename in os.listdir(self.training_image_dir):
            if not filename.endswith('.jpg'):
                continue
            filepath = os.path.join(self.training_image_dir, filename)
            try:
                pil_image = Image.open(filepath).convert('L')
                image_np = np.array(pil_image, 'uint8')
                # Format: name.serial.id.samplenum.jpg
                parts = filename.split(".")
                serial_id = int(parts[1])
                faces.append(image_np)
                ids.append(serial_id)
            except Exception as e:
                print(f"Bỏ qua file {filename}: {e}")
                continue

        return faces, ids

    def process_frame(self, image, students_dict):
        """
        Xử lý 1 frame: detect → recognize → anti-spoof.

        Args:
            image: numpy array (BGR)
            students_dict: dict {serial_id: {"id": id, "name": name}}

        Returns:
            list of dict:
            [
                {
                    "bbox": [x, y, w, h],
                    "name": str,
                    "student_id": str or None,
                    "serial": int or None,
                    "confidence": float,
                    "is_known": bool,
                    "is_spoofed": bool,
                    "spoof_score": float,
                    "spoof_reason": str
                },
                ...
            ]
        """
        results = []
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        faces = self.detect_faces(image)

        for (x, y, w, h) in faces:
            face_gray = gray[y:y + h, x:x + w]
            face_color = image[y:y + h, x:x + w]

            # Nhận dạng
            serial_id, confidence = self.recognize_face(face_gray)

            # Anti-spoofing
            is_fake, spoof_score, spoof_reason = self.is_spoofed(face_color)

            if serial_id is not None and serial_id in students_dict:
                student = students_dict[serial_id]
                results.append({
                    "bbox": [int(x), int(y), int(w), int(h)],
                    "name": student["name"],
                    "student_id": student["id"],
                    "serial": serial_id,
                    "confidence": float(confidence) if confidence else 0,
                    "is_known": True,
                    "is_spoofed": is_fake,
                    "spoof_score": float(spoof_score),
                    "spoof_reason": spoof_reason
                })
            else:
                results.append({
                    "bbox": [int(x), int(y), int(w), int(h)],
                    "name": "NGƯỜI LẠ",
                    "student_id": None,
                    "serial": None,
                    "confidence": float(confidence) if confidence else 0,
                    "is_known": False,
                    "is_spoofed": is_fake,
                    "spoof_score": float(spoof_score),
                    "spoof_reason": spoof_reason
                })

        return results
