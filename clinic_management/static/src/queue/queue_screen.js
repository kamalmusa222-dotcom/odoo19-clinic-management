/* Clinic calling screen: polls the queue and announces new calls by voice. */
(function () {
    "use strict";
    const isArabic = (document.documentElement.lang || "").toLowerCase().startsWith("ar");
    const T = isArabic
        ? { doctor: "الطبيب", room: "الغرفة", waiting: "في الانتظار", now: "الآن", none: "لا يوجد",
            say: (n, d, r) => `المراجع رقم ${n}، يرجى التوجه إلى ${d}${r ? "، " + r : ""}` }
        : { doctor: "Doctor", room: "Room", waiting: "Waiting", now: "Now", none: "None",
            say: (n, d, r) => `Patient number ${n}, please proceed to ${d}${r ? ", " + r : ""}` };
    let soundOn = false;
    let lastKey = null;
    let first = true;

    const $ = (id) => document.getElementById(id);
    const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);

    function speak(text) {
        if (!soundOn || !("speechSynthesis" in window)) {
            return;
        }
        const chime = new (window.AudioContext || window.webkitAudioContext)();
        const osc = chime.createOscillator();
        osc.frequency.value = 880;
        osc.connect(chime.destination);
        osc.start();
        osc.stop(chime.currentTime + 0.25);
        setTimeout(() => {
            const u = new SpeechSynthesisUtterance(text);
            u.lang = isArabic ? "ar-SA" : "en-US";
            u.rate = 0.9;
            window.speechSynthesis.speak(u);
        }, 400);
    }

    function render(data) {
        const grid = $("q_grid");
        grid.innerHTML = (data.doctors || []).map((d) => `
            <div class="q-card">
                <div class="fs-4 fw-bold">${esc(d.doctor)}</div>
                <div class="opacity-75 mb-2">${esc(d.specialty)}${d.room ? " · " + esc(d.room) : ""}</div>
                <div class="d-flex align-items-end gap-3">
                    <div><div class="small opacity-75">${T.now}</div><div class="q-num">${d.current || "—"}</div></div>
                    <div class="q-waiting flex-grow-1"><div class="small opacity-75">${T.waiting}</div>
                        ${(d.waiting || []).map((n) => `<span>${n}</span>`).join("") || `<span class="opacity-50">${T.none}</span>`}
                    </div>
                </div>
            </div>`).join("");
        $("q_empty").style.display = (data.doctors || []).length ? "none" : "block";
        const call = data.last_call;
        if (call) {
            $("q_call_number").textContent = call.number;
            $("q_call_doctor").textContent = call.doctor;
            $("q_call_room").textContent = call.room || "";
            if (call.key !== lastKey) {
                if (!first) {
                    const box = $("q_call");
                    box.classList.remove("q-flash");
                    void box.offsetWidth;
                    box.classList.add("q-flash");
                    speak(T.say(call.number, call.doctor, call.room));
                }
                lastKey = call.key;
            }
        }
        first = false;
    }

    async function poll() {
        try {
            const res = await fetch("/clinic/queue/data", { credentials: "same-origin" });
            if (res.ok) {
                render(await res.json());
            }
        } catch {
            // network hiccup: try again on the next tick
        }
    }

    function clock() {
        $("q_clock").textContent = new Date().toLocaleTimeString(isArabic ? "ar-SA" : "en-GB", { hour: "2-digit", minute: "2-digit" });
    }

    document.addEventListener("DOMContentLoaded", () => {
        $("q_sound").addEventListener("click", (ev) => {
            soundOn = true;
            ev.currentTarget.style.display = "none";
            speak(isArabic ? "تم تفعيل الصوت" : "Sound enabled");
        });
        clock();
        poll();
        setInterval(poll, 4000);
        setInterval(clock, 15000);
    });
})();
