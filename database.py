"""
Database Module
Quản lý SQLite database cho hệ thống điểm danh.
Hỗ trợ migrate từ CSV cũ, xuất Excel.
"""

import sqlite3
import os
import csv
from datetime import datetime, date
from contextlib import contextmanager

try:
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    HAS_OPENPYXL = True
except ImportError:
    HAS_OPENPYXL = False


class Database:
    """Quản lý database SQLite."""

    def __init__(self, db_path):
        self.db_path = db_path
        self.init_db()

    @contextmanager
    def get_connection(self):
        """Context manager cho database connection."""
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def init_db(self):
        """Tạo các bảng cần thiết."""
        with self.get_connection() as conn:
            cursor = conn.cursor()

            # Bảng sinh viên/nhân viên
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS students (
                    serial INTEGER PRIMARY KEY,
                    student_id TEXT NOT NULL,
                    name TEXT NOT NULL,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            ''')

            # Bảng điểm danh
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS attendance (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    student_serial INTEGER NOT NULL,
                    student_id TEXT NOT NULL,
                    name TEXT NOT NULL,
                    date TEXT NOT NULL,
                    check_in_time TEXT,
                    check_out_time TEXT,
                    status TEXT DEFAULT 'checked_in',
                    is_spoofed INTEGER DEFAULT 0,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    UNIQUE(student_serial, date)
                )
            ''')

    def migrate_from_csv(self, student_details_csv):
        """Import dữ liệu từ file CSV cũ."""
        if not os.path.isfile(student_details_csv):
            return 0

        imported = 0
        with open(student_details_csv, 'r', encoding='utf-8-sig') as f:
            reader = csv.reader(f)
            header = True
            for row in reader:
                if header:
                    header = False
                    continue
                if len(row) >= 5 and row[0].strip():
                    try:
                        serial = int(row[0].strip())
                        student_id = row[2].strip()
                        name = row[4].strip()
                        if serial and student_id and name:
                            self.add_student(serial, student_id, name)
                            imported += 1
                    except (ValueError, IndexError):
                        continue
        return imported

    def add_student(self, serial, student_id, name):
        """Thêm sinh viên/nhân viên mới."""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            try:
                cursor.execute(
                    'INSERT OR REPLACE INTO students (serial, student_id, name) VALUES (?, ?, ?)',
                    (serial, student_id, name)
                )
                return True
            except sqlite3.IntegrityError:
                return False

    def get_student(self, serial):
        """Lấy thông tin sinh viên theo serial."""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('SELECT * FROM students WHERE serial = ?', (serial,))
            row = cursor.fetchone()
            if row:
                return dict(row)
            return None

    def get_all_students(self):
        """Lấy tất cả sinh viên."""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('SELECT * FROM students ORDER BY serial')
            return [dict(row) for row in cursor.fetchall()]

    def get_students_dict(self):
        """Lấy dict {serial: {id, name}} để dùng cho face engine."""
        students = self.get_all_students()
        return {s['serial']: {"id": s['student_id'], "name": s['name']} for s in students}

    def get_next_serial(self):
        """Lấy serial tiếp theo."""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('SELECT MAX(serial) FROM students')
            result = cursor.fetchone()
            max_serial = result[0] if result[0] else 0
            return max_serial + 1

    def get_student_count(self):
        """Đếm tổng số sinh viên."""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('SELECT COUNT(*) FROM students')
            return cursor.fetchone()[0]

    def record_attendance(self, student_serial, student_id, name, att_type='check_in', is_spoofed=False):
        """
        Ghi nhận điểm danh.

        Args:
            student_serial: Serial của sinh viên
            student_id: ID sinh viên
            name: Tên sinh viên
            att_type: 'check_in' hoặc 'check_out'
            is_spoofed: True nếu phát hiện giả mạo

        Returns:
            (success: bool, message: str, record: dict or None)
        """
        today = date.today().strftime('%Y-%m-%d')
        now = datetime.now().strftime('%H:%M:%S')

        with self.get_connection() as conn:
            cursor = conn.cursor()

            # Kiểm tra đã điểm danh chưa
            cursor.execute(
                'SELECT * FROM attendance WHERE student_serial = ? AND date = ?',
                (student_serial, today)
            )
            existing = cursor.fetchone()

            if existing:
                existing_dict = dict(existing)
                if att_type == 'check_in':
                    return False, f"{name} đã điểm danh vào lúc {existing_dict['check_in_time']}", existing_dict
                elif att_type == 'check_out':
                    if existing_dict['check_out_time']:
                        return False, f"{name} đã điểm danh ra lúc {existing_dict['check_out_time']}", existing_dict
                    cursor.execute(
                        'UPDATE attendance SET check_out_time = ?, status = ? WHERE id = ?',
                        (now, 'checked_out', existing_dict['id'])
                    )
                    cursor.execute(
                        'SELECT * FROM attendance WHERE id = ?', (existing_dict['id'],)
                    )
                    updated = dict(cursor.fetchone())
                    return True, f"{name} đã điểm danh ra lúc {now}", updated
            else:
                if att_type == 'check_out':
                    return False, f"{name} chưa điểm danh vào!", None

                cursor.execute(
                    '''INSERT INTO attendance
                    (student_serial, student_id, name, date, check_in_time, status, is_spoofed)
                    VALUES (?, ?, ?, ?, ?, ?, ?)''',
                    (student_serial, student_id, name, today, now,
                     'checked_in', 1 if is_spoofed else 0)
                )
                cursor.execute(
                    'SELECT * FROM attendance WHERE id = ?', (cursor.lastrowid,)
                )
                new_record = dict(cursor.fetchone())
                return True, f"{name} điểm danh vào lúc {now}", new_record

    def get_attendance_today(self):
        """Lấy danh sách điểm danh hôm nay."""
        today = date.today().strftime('%Y-%m-%d')
        return self.get_attendance_by_date(today)

    def get_attendance_by_date(self, date_str):
        """Lấy danh sách điểm danh theo ngày."""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                'SELECT * FROM attendance WHERE date = ? ORDER BY check_in_time',
                (date_str,)
            )
            return [dict(row) for row in cursor.fetchall()]

    def get_attendance_count_today(self):
        """Đếm số người đã điểm danh hôm nay."""
        today = date.today().strftime('%Y-%m-%d')
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('SELECT COUNT(*) FROM attendance WHERE date = ?', (today,))
            return cursor.fetchone()[0]

    def get_available_dates(self):
        """Lấy danh sách các ngày có dữ liệu điểm danh."""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('SELECT DISTINCT date FROM attendance ORDER BY date DESC')
            return [row['date'] for row in cursor.fetchall()]

    def export_excel(self, date_str, output_path):
        """
        Xuất danh sách điểm danh ra file Excel.

        Returns:
            (success: bool, message: str)
        """
        if not HAS_OPENPYXL:
            return False, "Thư viện openpyxl chưa được cài đặt!"

        records = self.get_attendance_by_date(date_str)

        wb = Workbook()
        ws = wb.active
        ws.title = f"Điểm danh {date_str}"

        # Style
        header_font = Font(name='Arial', bold=True, size=12, color='FFFFFF')
        header_fill = PatternFill(start_color='1a237e', end_color='1a237e', fill_type='solid')
        header_alignment = Alignment(horizontal='center', vertical='center')
        border = Border(
            left=Side(style='thin'),
            right=Side(style='thin'),
            top=Side(style='thin'),
            bottom=Side(style='thin')
        )

        # Title
        ws.merge_cells('A1:G1')
        title_cell = ws['A1']
        title_cell.value = f"DANH SÁCH ĐIỂM DANH - {date_str}"
        title_cell.font = Font(name='Arial', bold=True, size=16, color='1a237e')
        title_cell.alignment = Alignment(horizontal='center', vertical='center')
        ws.row_dimensions[1].height = 40

        # Empty row
        ws.row_dimensions[2].height = 10

        # Headers
        headers = ['STT', 'Mã SV', 'Họ và Tên', 'Ngày', 'Giờ Vào', 'Giờ Ra', 'Trạng Thái']
        for col, header in enumerate(headers, 1):
            cell = ws.cell(row=3, column=col, value=header)
            cell.font = header_font
            cell.fill = header_fill
            cell.alignment = header_alignment
            cell.border = border

        # Data rows
        status_fill_in = PatternFill(start_color='fff3e0', end_color='fff3e0', fill_type='solid')
        status_fill_out = PatternFill(start_color='e8f5e9', end_color='e8f5e9', fill_type='solid')
        spoof_fill = PatternFill(start_color='ffcdd2', end_color='ffcdd2', fill_type='solid')

        for idx, record in enumerate(records, 1):
            row_num = idx + 3
            status_text = "Đã ra" if record['check_out_time'] else "Đang trong"
            if record['is_spoofed']:
                status_text += " ⚠️ Nghi giả mạo"

            values = [
                idx,
                record['student_id'],
                record['name'],
                record['date'],
                record['check_in_time'] or '',
                record['check_out_time'] or '',
                status_text
            ]

            row_fill = spoof_fill if record['is_spoofed'] else (
                status_fill_out if record['check_out_time'] else status_fill_in
            )

            for col, value in enumerate(values, 1):
                cell = ws.cell(row=row_num, column=col, value=value)
                cell.border = border
                cell.alignment = Alignment(horizontal='center', vertical='center')
                cell.fill = row_fill

        # Column widths
        widths = [8, 15, 25, 15, 12, 12, 20]
        for col, width in enumerate(widths, 1):
            ws.column_dimensions[chr(64 + col)].width = width

        # Summary
        summary_row = len(records) + 5
        ws.cell(row=summary_row, column=1, value="Tổng kết:").font = Font(bold=True, size=11)
        ws.cell(row=summary_row + 1, column=1, value=f"Tổng số điểm danh: {len(records)}")
        checked_out = sum(1 for r in records if r['check_out_time'])
        ws.cell(row=summary_row + 2, column=1, value=f"Đã ra: {checked_out}")
        ws.cell(row=summary_row + 3, column=1, value=f"Đang trong: {len(records) - checked_out}")
        spoofed = sum(1 for r in records if r['is_spoofed'])
        if spoofed:
            ws.cell(row=summary_row + 4, column=1,
                    value=f"⚠️ Nghi giả mạo: {spoofed}").font = Font(color='FF0000', bold=True)

        try:
            wb.save(output_path)
            return True, f"Đã xuất file Excel: {output_path}"
        except Exception as e:
            return False, f"Lỗi xuất Excel: {str(e)}"

    def update_student_csv(self, csv_path):
        """Cập nhật lại file CSV để tương thích với code cũ."""
        students = self.get_all_students()
        with open(csv_path, 'w', newline='', encoding='utf-8-sig') as f:
            writer = csv.writer(f)
            writer.writerow(['SERIAL NO.', '', 'ID', '', 'NAME'])
            for s in students:
                writer.writerow([s['serial'], '', s['student_id'], '', s['name']])
