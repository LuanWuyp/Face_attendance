/**
 * Camera Module - Xử lý camera cho trang điểm danh
 * Capture frame từ webcam, gửi lên server, vẽ bounding boxes
 */

let attendanceStream = null;
let attendanceInterval = null;
let isScanning = false;

/**
 * Bật camera cho trang điểm danh
 */
async function toggleCamera() {
    const video = document.getElementById('attendance-video');
    const dot = document.getElementById('att-cam-dot');
    const status = document.getElementById('att-cam-status');
    const btn = document.getElementById('btn-camera-toggle');

    if (attendanceStream) {
        // Tắt camera
        attendanceStream.getTracks().forEach(t => t.stop());
        attendanceStream = null;
        video.srcObject = null;
        dot.classList.remove('active');
        status.textContent = 'Camera tắt';
        btn.textContent = '🔄 Bật Camera';
        stopAttendance();
    } else {
        // Bật camera
        try {
            attendanceStream = await navigator.mediaDevices.getUserMedia({
                video: {
                    width: { ideal: 1280 },
                    height: { ideal: 720 },
                    facingMode: 'user'
                }
            });
            video.srcObject = attendanceStream;
            dot.classList.add('active');
            status.textContent = 'Camera sẵn sàng';
            btn.textContent = '⏹️ Tắt Camera';
        } catch (e) {
            showToast('Không thể truy cập camera: ' + e.message, 'error');
            status.textContent = 'Lỗi camera';
        }
    }
}

/**
 * Bắt đầu quét điểm danh
 */
function startAttendance() {
    if (!attendanceStream) {
        // Auto-start camera first
        toggleCamera().then(() => {
            setTimeout(() => {
                if (attendanceStream) {
                    beginScanning();
                }
            }, 1000);
        });
        return;
    }
    beginScanning();
}

function beginScanning() {
    isScanning = true;
    document.getElementById('btn-start-attendance').style.display = 'none';
    document.getElementById('btn-stop-attendance').style.display = 'inline-flex';
    document.getElementById('face-count').style.display = 'block';
    document.getElementById('att-cam-status').textContent = 'Đang quét...';

    // Gửi frame mỗi 600ms để tránh quá tải server
    attendanceInterval = setInterval(sendAttendanceFrame, 600);
    showToast('Đang quét khuôn mặt...', 'info');
}

/**
 * Dừng quét điểm danh
 */
function stopAttendance() {
    isScanning = false;
    if (attendanceInterval) {
        clearInterval(attendanceInterval);
        attendanceInterval = null;
    }
    document.getElementById('btn-start-attendance').style.display = 'inline-flex';
    document.getElementById('btn-stop-attendance').style.display = 'none';

    const statusEl = document.getElementById('att-cam-status');
    if (statusEl) {
        statusEl.textContent = attendanceStream ? 'Camera sẵn sàng' : 'Camera tắt';
    }

    // Clear overlay
    const canvas = document.getElementById('attendance-canvas');
    if (canvas) {
        const ctx = canvas.getContext('2d');
        ctx.clearRect(0, 0, canvas.width, canvas.height);
    }
}

/**
 * Gửi 1 frame lên server để nhận dạng
 */
async function sendAttendanceFrame() {
    if (!isScanning || !attendanceStream) return;

    const video = document.getElementById('attendance-video');
    if (video.videoWidth === 0) return;

    // Capture frame
    const captureCanvas = document.createElement('canvas');
    captureCanvas.width = video.videoWidth;
    captureCanvas.height = video.videoHeight;
    const ctx = captureCanvas.getContext('2d');
    ctx.drawImage(video, 0, 0);
    const imageData = captureCanvas.toDataURL('image/jpeg', 0.75);

    try {
        const res = await fetch('/api/attendance/camera-frame', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                image: imageData,
                type: attendanceMode || 'check_in'
            })
        });
        const data = await res.json();

        if (data.success) {
            // Update face count
            const faceCountEl = document.getElementById('face-count');
            faceCountEl.textContent = data.face_count + ' khuôn mặt';
            faceCountEl.style.display = data.face_count > 0 ? 'block' : 'none';

            // Draw bounding boxes
            drawBoundingBoxes(data.faces, video);

            // Show attendance notifications
            if (data.attendance) {
                data.attendance.forEach(a => {
                    if (a.is_new) {
                        showToast(`✅ ${a.message}`, 'success');
                        refreshAttendanceTable();
                    }
                });
            }
        }
    } catch (e) {
        console.error('Frame send error:', e);
    }
}

/**
 * Vẽ bounding boxes lên canvas overlay
 */
function drawBoundingBoxes(faces, video) {
    const canvas = document.getElementById('attendance-canvas');
    if (!canvas) return;

    const container = document.getElementById('attendance-camera-container');
    canvas.width = container.clientWidth;
    canvas.height = container.clientHeight;

    const ctx = canvas.getContext('2d');
    ctx.clearRect(0, 0, canvas.width, canvas.height);

    if (!faces || faces.length === 0) return;

    // Scale factors
    const scaleX = canvas.width / video.videoWidth;
    const scaleY = canvas.height / video.videoHeight;

    faces.forEach(face => {
        const [x, y, w, h] = face.bbox;
        const sx = x * scaleX;
        const sy = y * scaleY;
        const sw = w * scaleX;
        const sh = h * scaleY;

        // Choose color based on status
        let color, bgColor, label;
        if (face.is_spoofed) {
            color = '#ff9800';
            bgColor = 'rgba(255, 152, 0, 0.85)';
            label = `⚠️ GIẢ MẠO: ${face.name}`;
        } else if (face.is_known) {
            color = '#10b981';
            bgColor = 'rgba(16, 185, 129, 0.85)';
            label = `${face.name}`;
        } else {
            color = '#ef4444';
            bgColor = 'rgba(239, 68, 68, 0.85)';
            label = '❓ NGƯỜI LẠ';
        }

        // Draw rectangle
        ctx.strokeStyle = color;
        ctx.lineWidth = 3;
        ctx.shadowColor = color;
        ctx.shadowBlur = 10;
        ctx.strokeRect(sx, sy, sw, sh);
        ctx.shadowBlur = 0;

        // Draw corner accents
        const cornerLen = 15;
        ctx.lineWidth = 4;
        ctx.strokeStyle = color;

        // Top-left
        ctx.beginPath();
        ctx.moveTo(sx, sy + cornerLen);
        ctx.lineTo(sx, sy);
        ctx.lineTo(sx + cornerLen, sy);
        ctx.stroke();

        // Top-right
        ctx.beginPath();
        ctx.moveTo(sx + sw - cornerLen, sy);
        ctx.lineTo(sx + sw, sy);
        ctx.lineTo(sx + sw, sy + cornerLen);
        ctx.stroke();

        // Bottom-left
        ctx.beginPath();
        ctx.moveTo(sx, sy + sh - cornerLen);
        ctx.lineTo(sx, sy + sh);
        ctx.lineTo(sx + cornerLen, sy + sh);
        ctx.stroke();

        // Bottom-right
        ctx.beginPath();
        ctx.moveTo(sx + sw - cornerLen, sy + sh);
        ctx.lineTo(sx + sw, sy + sh);
        ctx.lineTo(sx + sw, sy + sh - cornerLen);
        ctx.stroke();

        // Draw label background
        ctx.font = 'bold 13px Inter, sans-serif';
        const metrics = ctx.measureText(label);
        const labelWidth = metrics.width + 16;
        const labelHeight = 26;

        ctx.fillStyle = bgColor;
        ctx.shadowColor = 'rgba(0,0,0,0.3)';
        ctx.shadowBlur = 6;

        // Rounded rect for label
        const lx = sx;
        const ly = sy - labelHeight - 4;
        const lr = 6;
        ctx.beginPath();
        ctx.moveTo(lx + lr, ly);
        ctx.lineTo(lx + labelWidth - lr, ly);
        ctx.quadraticCurveTo(lx + labelWidth, ly, lx + labelWidth, ly + lr);
        ctx.lineTo(lx + labelWidth, ly + labelHeight - lr);
        ctx.quadraticCurveTo(lx + labelWidth, ly + labelHeight, lx + labelWidth - lr, ly + labelHeight);
        ctx.lineTo(lx + lr, ly + labelHeight);
        ctx.quadraticCurveTo(lx, ly + labelHeight, lx, ly + labelHeight - lr);
        ctx.lineTo(lx, ly + lr);
        ctx.quadraticCurveTo(lx, ly, lx + lr, ly);
        ctx.closePath();
        ctx.fill();

        ctx.shadowBlur = 0;

        // Draw label text
        ctx.fillStyle = '#ffffff';
        ctx.textBaseline = 'middle';
        ctx.fillText(label, lx + 8, ly + labelHeight / 2);
    });
}

// Cleanup on page leave
window.addEventListener('beforeunload', () => {
    if (attendanceStream) {
        attendanceStream.getTracks().forEach(t => t.stop());
    }
    if (attendanceInterval) clearInterval(attendanceInterval);
});
