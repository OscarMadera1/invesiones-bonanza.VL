// Función para mostrar mensajes de notificación flotantes
function showAppMessage(message, type = 'info') {
    const messageBox = document.getElementById('appMessageBox');
    const messageText = document.getElementById('appMessageText');
    if (!messageBox || !messageText) return;

    messageText.textContent = message;
    messageBox.className = 'app-message-box show ' + type;

    setTimeout(() => {
        messageBox.classList.remove('show');
    }, 5000);
}

document.addEventListener('DOMContentLoaded', function () {
    // Marcar enlace activo en el sidebar según la ruta actual
    const currentPath = window.location.pathname;
    const navLinks = document.querySelectorAll('.sidebar-nav .nav-link[href]');
    let bestMatch = null;
    let bestLength = -1;

    navLinks.forEach(link => {
        const href = link.getAttribute('href');
        if (!href || href.startsWith('#')) return;
        link.classList.remove('active');

        if (href === '/') {
            if (currentPath === '/' && bestLength < 1) {
                bestMatch = link;
                bestLength = 1;
            }
        } else if (currentPath.startsWith(href) && href.length > bestLength) {
            bestMatch = link;
            bestLength = href.length;
        }
    });

    if (bestMatch) {
        bestMatch.classList.add('active');
    }

    // Toggle sidebar en móvil
    const sidebarElement = document.getElementById('sidebar');
    const navbarTogglerSidebar = document.querySelector('.navbar-toggler-sidebar');
    if (navbarTogglerSidebar && sidebarElement) {
        navbarTogglerSidebar.addEventListener('click', function () {
            sidebarElement.classList.toggle('show');
        });
    }

    // Auto-ocultar mensajes de alerta Django después de 5 segundos
    const alerts = document.querySelectorAll('.alert-custom');
    alerts.forEach(alert => {
        setTimeout(() => {
            if (typeof bootstrap !== 'undefined' && bootstrap.Alert) {
                const bsAlert = bootstrap.Alert.getOrCreateInstance(alert);
                bsAlert.close();
            } else {
                alert.remove();
            }
        }, 5000);
    });
});
