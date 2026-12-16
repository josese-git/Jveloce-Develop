/**
 * Autos J. Veloce - AEPD / LSSI-CE Cookie Consent Manager
 * - Stores user decision for 180 days
 * - Equal visual prominence for Accept / Reject / Configure
 * - Analytics disabled by default until explicit consent
 * - Re-openable from any element with [data-open-cookie-settings]
 */
(function () {
    'use strict';

    const STORAGE_KEY = 'jveloce_cookie_consent_v1';
    const CONSENT_TTL_MS = 180 * 24 * 60 * 60 * 1000; // 180 días

    function readConsent() {
        try {
            const raw = window.localStorage.getItem(STORAGE_KEY);
            if (!raw) return null;
            const parsed = JSON.parse(raw);
            if (!parsed || typeof parsed.timestamp !== 'number') return null;
            if (Date.now() - parsed.timestamp > CONSENT_TTL_MS) {
                window.localStorage.removeItem(STORAGE_KEY);
                return null;
            }
            return {
                necessary: true,
                analytics: Boolean(parsed.analytics),
                timestamp: parsed.timestamp
            };
        } catch (err) {
            return null;
        }
    }

    function writeConsent(analyticsAccepted) {
        const payload = {
            necessary: true,
            analytics: Boolean(analyticsAccepted),
            timestamp: Date.now()
        };
        try {
            window.localStorage.setItem(STORAGE_KEY, JSON.stringify(payload));
        } catch (err) {
            // Ignore storage quota or private mode errors
        }
        window.dispatchEvent(new CustomEvent('jveloce:cookie-consent', { detail: payload }));
        return payload;
    }

    function createBannerAndModal() {
        if (document.getElementById('jvCookieBanner')) return;

        const banner = document.createElement('aside');
        banner.id = 'jvCookieBanner';
        banner.className = 'jv-cookie-banner';
        banner.setAttribute('role', 'region');
        banner.setAttribute('aria-label', 'Aviso de cookies');
        banner.hidden = true;
        banner.innerHTML = `
            <div class="jv-cookie-banner-top">
                <div class="jv-cookie-icon" aria-hidden="true">
                    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                        <path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"></path>
                        <path d="M9 12l2 2 4-4"></path>
                    </svg>
                </div>
                <div class="jv-cookie-text">
                    <h2>Tu privacidad en Autos J. Veloce</h2>
                    <p>Utilizamos cookies técnicas necesarias para que la web funcione correctamente y, solo si nos das tu permiso, cookies de analítica para medir visitas de forma agregada y mejorar el catálogo. Puedes aceptarlas, rechazar las opcionales o configurarlas en nuestra <a href="/politica-cookies.html">Política de Cookies</a>.</p>
                </div>
            </div>
            <div class="jv-cookie-actions">
                <button type="button" class="jv-cookie-btn jv-cookie-btn-accept" id="jvCookieAcceptAll">Aceptar todas</button>
                <button type="button" class="jv-cookie-btn" id="jvCookieRejectOptional">Rechazar opcionales</button>
                <button type="button" class="jv-cookie-btn" id="jvCookieOpenConfig">Configurar</button>
            </div>
        `;

        const modalBackdrop = document.createElement('div');
        modalBackdrop.id = 'jvCookieModalBackdrop';
        modalBackdrop.className = 'jv-cookie-modal-backdrop';
        modalBackdrop.setAttribute('role', 'dialog');
        modalBackdrop.setAttribute('aria-modal', 'true');
        modalBackdrop.setAttribute('aria-labelledby', 'jvCookieModalTitle');
        modalBackdrop.hidden = true;
        modalBackdrop.innerHTML = `
            <div class="jv-cookie-modal">
                <div class="jv-cookie-modal-header">
                    <h2 id="jvCookieModalTitle">Configuración de cookies</h2>
                    <button type="button" class="jv-cookie-close" id="jvCookieCloseModal" aria-label="Cerrar configuración de cookies">
                        <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                            <line x1="18" y1="6" x2="6" y2="18"></line>
                            <line x1="6" y1="6" x2="18" y2="18"></line>
                        </svg>
                    </button>
                </div>
                <p class="jv-cookie-modal-intro">
                    Elige qué categorías de cookies deseas permitir. Puedes cambiar o revocar tu decisión en cualquier momento desde el enlace del pie de página o desde nuestra <a href="/politica-cookies.html">Política de Cookies</a>.
                </p>

                <div class="jv-cookie-category">
                    <div class="jv-cookie-category-head">
                        <span class="jv-cookie-category-title">Cookies técnicas necesarias</span>
                        <label class="jv-cookie-switch is-locked">
                            <span class="jv-cookie-switch-label">Siempre activas</span>
                            <input type="checkbox" checked disabled aria-label="Cookies técnicas necesarias siempre activas">
                            <span class="jv-cookie-slider"></span>
                        </label>
                    </div>
                    <p class="jv-cookie-category-desc">
                        Imprescindibles para recordar tu elección sobre las cookies, cargar el catálogo de vehículos con seguridad y garantizar el funcionamiento básico de la web.
                    </p>
                </div>

                <div class="jv-cookie-category">
                    <div class="jv-cookie-category-head">
                        <span class="jv-cookie-category-title">Cookies de analítica y medición</span>
                        <label class="jv-cookie-switch" for="jvCookieAnalyticsToggle">
                            <input type="checkbox" id="jvCookieAnalyticsToggle">
                            <span class="jv-cookie-slider"></span>
                        </label>
                    </div>
                    <p class="jv-cookie-category-desc">
                        Nos permiten conocer de forma agregada y anónima qué secciones y vehículos resultan más útiles para mejorar el escaparate. Permanecen desactivadas salvo que las actives expresamente.
                    </p>
                </div>

                <div class="jv-cookie-modal-actions">
                    <button type="button" class="jv-cookie-btn" id="jvCookieSavePrefs">Guardar preferencias</button>
                    <button type="button" class="jv-cookie-btn jv-cookie-btn-accept" id="jvCookieModalAcceptAll">Aceptar todas</button>
                </div>
            </div>
        `;

        document.body.appendChild(banner);
        document.body.appendChild(modalBackdrop);

        const analyticsToggle = document.getElementById('jvCookieAnalyticsToggle');

        function hideBanner() {
            banner.hidden = true;
        }

        function showBanner() {
            banner.hidden = false;
        }

        function openModal() {
            const current = readConsent();
            analyticsToggle.checked = Boolean(current && current.analytics);
            modalBackdrop.hidden = false;
            document.getElementById('jvCookieCloseModal').focus();
        }

        function closeModal() {
            modalBackdrop.hidden = true;
        }

        document.getElementById('jvCookieAcceptAll').addEventListener('click', () => {
            writeConsent(true);
            hideBanner();
            closeModal();
        });

        document.getElementById('jvCookieRejectOptional').addEventListener('click', () => {
            writeConsent(false);
            hideBanner();
            closeModal();
        });

        document.getElementById('jvCookieOpenConfig').addEventListener('click', () => {
            openModal();
        });

        document.getElementById('jvCookieCloseModal').addEventListener('click', () => {
            closeModal();
        });

        modalBackdrop.addEventListener('click', (event) => {
            if (event.target === modalBackdrop) {
                closeModal();
            }
        });

        document.addEventListener('keydown', (event) => {
            if (event.key === 'Escape' && !modalBackdrop.hidden) {
                closeModal();
            }
        });

        document.getElementById('jvCookieSavePrefs').addEventListener('click', () => {
            writeConsent(analyticsToggle.checked);
            hideBanner();
            closeModal();
        });

        document.getElementById('jvCookieModalAcceptAll').addEventListener('click', () => {
            analyticsToggle.checked = true;
            writeConsent(true);
            hideBanner();
            closeModal();
        });

        document.addEventListener('click', (event) => {
            const trigger = event.target.closest('[data-open-cookie-settings]');
            if (trigger) {
                event.preventDefault();
                openModal();
            }
        });

        window.JVeloceCookies = {
            getConsent: readConsent,
            hasAnalyticsConsent: function () {
                const c = readConsent();
                return Boolean(c && c.analytics);
            },
            openSettings: openModal
        };

        const existing = readConsent();
        if (!existing) {
            showBanner();
        } else {
            window.dispatchEvent(new CustomEvent('jveloce:cookie-consent', { detail: existing }));
        }
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', createBannerAndModal);
    } else {
        createBannerAndModal();
    }
})();
