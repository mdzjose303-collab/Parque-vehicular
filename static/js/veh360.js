(function () {
    function pad3(n) {
        return String(n).padStart(3, '0');
    }

    function init(el) {
        if (el.dataset.veh360Ready === '1') return;
        el.dataset.veh360Ready = '1';

        const img = el.querySelector('img');
        const base = el.dataset.base;
        const frames = parseInt(el.dataset.frames || '36', 10);
        const ext = el.dataset.ext || 'png';

        if (!img || !base || !frames || !ext) return;

        let current = 1;
        let startX = 0;
        let startFrame = 1;
        let dragging = false;
        const pxPerFrame = 18;
        const preloadedFrames = [];

        for (let i = 1; i <= frames; i++) {
            const frameSrc = `${base}/frame_${pad3(i)}.${ext}`;
            const preloaded = new Image();
            preloaded.src = frameSrc;
            preloadedFrames[i] = preloaded;
        }

        function setFrame(frame) {
            while (frame < 1) frame += frames;
            while (frame > frames) frame -= frames;

            current = frame;
            img.src = preloadedFrames[current]?.src || `${base}/frame_${pad3(current)}.${ext}`;
        }

        el.addEventListener('pointerdown', function (event) {
            dragging = true;
            startX = event.clientX;
            startFrame = current;
            el.setPointerCapture(event.pointerId);
            el.style.cursor = 'grabbing';
            event.preventDefault();
        });

        el.addEventListener('pointermove', function (event) {
            if (!dragging) return;

            const dx = event.clientX - startX;
            const delta = Math.round(dx / pxPerFrame);
            setFrame(startFrame + delta);
            event.preventDefault();
        });

        function stopDragging() {
            dragging = false;
            el.style.cursor = 'grab';
        }

        el.addEventListener('pointerup', stopDragging);
        el.addEventListener('pointercancel', stopDragging);
        el.addEventListener('pointerleave', function () {
            if (!dragging) el.style.cursor = 'grab';
        });

        el.style.touchAction = 'none';
        el.style.cursor = 'grab';
    }

    function initAll() {
        document.querySelectorAll('[data-veh360]').forEach(init);
    }

    if (document.readyState === 'loading') {
        window.addEventListener('DOMContentLoaded', initAll);
    } else {
        initAll();
    }

    window.initVeh360 = initAll;
})();
