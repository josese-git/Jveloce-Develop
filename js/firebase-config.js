import { initializeApp } from "https://www.gstatic.com/firebasejs/9.23.0/firebase-app.js";
import { getFirestore } from "https://www.gstatic.com/firebasejs/9.23.0/firebase-firestore.js";
import { getStorage } from "https://www.gstatic.com/firebasejs/9.23.0/firebase-storage.js";

const firebaseConfig = {
    apiKey: "AIzaSyAKr2_t_-JjzeiO8G8vQUkitqgDXi49ih0",
    authDomain: "jveloce-cf602.firebaseapp.com",
    projectId: "jveloce-cf602",
    storageBucket: "jveloce-cf602.firebasestorage.app",
    messagingSenderId: "779415799900",
    appId: "1:779415799900:web:759f5e87559312550dfe99",
    measurementId: "G-YSCZ95T9LY"
};

const ADMIN_EMAIL = "julio@autosjveloce.com";

const app = initializeApp(firebaseConfig);
const db = getFirestore(app);
const storage = getStorage(app);

// Cargar Firebase Analytics únicamente si el usuario ha otorgado consentimiento expreso
let analyticsInstance = null;
async function initAnalyticsIfConsented() {
    if (analyticsInstance) return;
    try {
        const raw = window.localStorage.getItem('jveloce_cookie_consent_v1');
        if (!raw) return;
        const parsed = JSON.parse(raw);
        const maxAgeMs = 180 * 24 * 60 * 60 * 1000;
        if (!parsed || !parsed.analytics || (Date.now() - parsed.timestamp > maxAgeMs)) return;
        const { getAnalytics } = await import("https://www.gstatic.com/firebasejs/9.23.0/firebase-analytics.js");
        analyticsInstance = getAnalytics(app);
    } catch (err) {
        // Sin consentimiento o entorno sin soporte de analítica
    }
}

initAnalyticsIfConsented();
window.addEventListener('jveloce:cookie-consent', (event) => {
    if (event.detail && event.detail.analytics) {
        initAnalyticsIfConsented();
    }
});

export { app, db, storage, ADMIN_EMAIL };
export { ref, uploadBytes, getDownloadURL } from "https://www.gstatic.com/firebasejs/9.23.0/firebase-storage.js";
