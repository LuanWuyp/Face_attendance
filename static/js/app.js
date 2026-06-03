/**
 * App.js - General JavaScript cho hệ thống điểm danh
 * Toast notifications, clock, utilities
 */

// ==================== REAL-TIME CLOCK ====================

function updateClock() {
    const now = new Date();
    const time = now.toLocaleTimeString('vi-VN', { hour12: false });
    const date = now.toLocaleDateString('vi-VN', {
        weekday: 'long',
        day: '2-digit',
        month: '2-digit',
        year: 'numeric'
    });

    // Navbar clock
    const navClock = document.getElementById('nav-clock');
    if (navClock) {
        navClock.textContent = `${date}  |  ${time}`;
    }

    // Big clock on dashboard
    const bigClock = document.getElementById('live-clock-big');
    if (bigClock) {
        bigClock.textContent = time;
    }
}

// Update clock every second
setInterval(updateClock, 1000);
updateClock();

// ==================== TOAST NOTIFICATIONS ====================

/**
 * Hiển thị toast notification
 * @param {string} message - Nội dung thông báo
 * @param {string} type - 'success' | 'error' | 'warning' | 'info'
 * @param {number} duration - Thời gian hiển thị (ms), mặc định 4000
 */
function showToast(message, type = 'info', duration = 4000) {
    const container = document.getElementById('toast-container');
    if (!container) return;

    const toast = document.createElement('div');
    toast.className = `toast toast-${type}`;

    const icons = {
        success: '✅',
        error: '❌',
        warning: '⚠️',
        info: 'ℹ️'
    };

    toast.innerHTML = `<span>${icons[type] || 'ℹ️'}</span><span>${message}</span>`;
    container.appendChild(toast);

    // Auto remove
    setTimeout(() => {
        toast.style.animation = 'slideOutRight 0.3s ease forwards';
        setTimeout(() => {
            if (toast.parentNode) {
                toast.parentNode.removeChild(toast);
            }
        }, 300);
    }, duration);
}

// ==================== ANIMATIONS ====================

// Animate elements when they appear in viewport
function initScrollAnimations() {
    const observer = new IntersectionObserver((entries) => {
        entries.forEach(entry => {
            if (entry.isIntersecting) {
                entry.target.classList.add('animate-in');
                observer.unobserve(entry.target);
            }
        });
    }, { threshold: 0.1 });

    document.querySelectorAll('.card, .stat-card').forEach(el => {
        observer.observe(el);
    });
}

// Run on DOM ready
document.addEventListener('DOMContentLoaded', () => {
    initScrollAnimations();
});
