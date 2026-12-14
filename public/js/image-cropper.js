// Reusable fixed-frame photo cropper (route color swatches, later sector photos).
// The frame (crop box) stays fixed and highlighted; the photo is dragged / pinched / wheel-zoomed under it.
// Cropper.js is loaded on first use. Needs bootstrap-icons for the toolbar icons.
// Usage:
//   const result = await ImageCropper.open({ container, file, aspectRatio: 9/4, outputWidth: 180, outputHeight: 80, enhance: true });
//   // enhance = white balance + boost contrast/saturation of the output (gym lighting makes hold photos look dull and yellow)
//   // result = { blob, canvas } or null when cancelled
window.ImageCropper = (function () {
  const CROPPER_JS = { src: 'https://cdn.jsdelivr.net/npm/cropperjs@1.6.2/dist/cropper.min.js',
    integrity: 'sha384-jrOgQzBlDeUNdmQn3rUt/PZD+pdcRBdWd/HWRqRo+n2OR2QtGyjSaJC0GiCeH+ir' };
  const CROPPER_CSS = { href: 'https://cdn.jsdelivr.net/npm/cropperjs@1.6.2/dist/cropper.min.css',
    integrity: 'sha384-6LFfkTKLRlzFtgx8xsWyBdKGpcMMQTkv+dB7rAbugeJAu1Ym2q1Aji1cjHBG12Xh' };
  // camera photos are downscaled before cropping to keep memory use reasonable on phones
  const MAX_SOURCE_SIZE = 2000;

  let loading = null;
  function loadCropper() {
    if (window.Cropper) return Promise.resolve();
    if (loading) return loading;
    loading = new Promise((resolve, reject) => {
      const css = document.createElement('link');
      Object.assign(css, { rel: 'stylesheet', href: CROPPER_CSS.href, integrity: CROPPER_CSS.integrity, crossOrigin: 'anonymous' });
      document.head.appendChild(css);
      const js = document.createElement('script');
      Object.assign(js, { src: CROPPER_JS.src, integrity: CROPPER_JS.integrity, crossOrigin: 'anonymous' });
      js.onload = () => resolve();
      js.onerror = () => { loading = null; js.remove(); reject(new Error('Cropper.js failed to load')); };
      document.head.appendChild(js);
    });
    return loading;
  }

  const tr = (key, fallback) => {
    const v = typeof getTranslation === 'function' ? getTranslation(key) : null;
    return v && v !== key ? v : fallback;
  };

  function canvasToBlob(canvas, type, quality) {
    return new Promise(resolve => canvas.toBlob(resolve, type, quality));
  }

  // returns an object URL of the photo, EXIF orientation applied and downscaled
  async function prepareSource(file) {
    try {
      const bmp = await createImageBitmap(file, { imageOrientation: 'from-image' });
      const scale = Math.min(1, MAX_SOURCE_SIZE / Math.max(bmp.width, bmp.height));
      if (scale === 1 && file.size < 3 * 1024 * 1024) { bmp.close(); return URL.createObjectURL(file); }
      const c = document.createElement('canvas');
      c.width = Math.round(bmp.width * scale);
      c.height = Math.round(bmp.height * scale);
      c.getContext('2d').drawImage(bmp, 0, 0, c.width, c.height);
      bmp.close();
      return URL.createObjectURL(await canvasToBlob(c, 'image/jpeg', 0.92));
    } catch (e) {
      // createImageBitmap may not decode some formats the <img> element can
      return URL.createObjectURL(file);
    }
  }

  const luma = (r, g, b) => 0.299 * r + 0.587 * g + 0.114 * b;
  const sat = (r, g, b) => { const max = Math.max(r, g, b); return max ? (max - Math.min(r, g, b)) / max : 0; };
  const clamp = v => v < 0 ? 0 : v > 255 ? 255 : v;

  // Warm gym light tints white areas yellow. When the brightest pixels are a tinted white
  // (not a colored hold), scale the channels so they become neutral. Gain is capped.
  // Warm casts (blue lowest) are corrected more strongly than others so e.g. light-blue holds stay blue.
  function whiteBalance(d, { brightShare = 0.05, maxSat = 0.2, maxWarmSat = 0.4, maxGain = 1.5 } = {}) {
    const hist = new Uint32Array(256);
    for (let i = 0; i < d.length; i += 4) hist[Math.round(luma(d[i], d[i + 1], d[i + 2]))]++;
    let threshold = 255;
    for (let acc = 0; threshold > 0; threshold--) { acc += hist[threshold]; if (acc >= (d.length / 4) * brightShare) break; }
    const sum = [0, 0, 0];
    let n = 0;
    for (let i = 0; i < d.length; i += 4) {
      if (Math.round(luma(d[i], d[i + 1], d[i + 2])) < threshold) continue;
      sum[0] += d[i]; sum[1] += d[i + 1]; sum[2] += d[i + 2]; n++;
    }
    const avg = sum.map(s => s / n);
    const target = Math.max(...avg);
    const warm = avg[2] <= avg[1] && avg[1] <= avg[0] + 10;
    if (!n || target < 120 || sat(...avg) > (warm ? maxWarmSat : maxSat)) return;
    const gain = avg.map(v => Math.min(maxGain, target / Math.max(v, 1)));
    for (let i = 0; i < d.length; i += 4) for (let c = 0; c < 3; c++) d[i + c] = clamp(d[i + c] * gain[c]);
  }

  // Makes colors pop: white balance, then stretches luminance between the 1st and 99th percentile
  // (limited, so a flat photo isn't turned into noise), then boosts saturation. Done per pixel
  // because canvas ctx.filter isn't available in older Safari.
  function enhanceCanvas(canvas, { saturation = 1.15, maxStretch = 1.6 } = {}) {
    const ctx = canvas.getContext('2d');
    const imageData = ctx.getImageData(0, 0, canvas.width, canvas.height);
    const d = imageData.data;
    whiteBalance(d);
    const hist = new Uint32Array(256);
    for (let i = 0; i < d.length; i += 4) hist[Math.round(luma(d[i], d[i + 1], d[i + 2]))]++;
    const total = d.length / 4;
    const percentile = p => { let acc = 0; for (let v = 0; v < 256; v++) { acc += hist[v]; if (acc >= total * p) return v; } return 255; };
    let lo = percentile(0.01), hi = percentile(0.99);
    const range = Math.max(hi - lo, 255 / maxStretch);
    const mid = (lo + hi) / 2;
    lo = Math.max(0, mid - range / 2);
    const scale = 255 / range;
    for (let i = 0; i < d.length; i += 4) {
      const r = (d[i] - lo) * scale, g = (d[i + 1] - lo) * scale, b = (d[i + 2] - lo) * scale;
      const y = luma(r, g, b);
      d[i] = clamp(y + (r - y) * saturation);
      d[i + 1] = clamp(y + (g - y) * saturation);
      d[i + 2] = clamp(y + (b - y) * saturation);
    }
    ctx.putImageData(imageData, 0, 0);
  }

  function loadImage(img, url) {
    return new Promise((resolve, reject) => {
      img.onload = () => resolve();
      img.onerror = () => reject(new Error('not an image'));
      img.src = url;
    });
  }

  function template() {
    const L = (k, f) => tr(k, f).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
    return `
<div class="image-cropper">
  <div class="ic-stage" style="height:min(60vh,420px);background:#222;border-radius:.375rem;overflow:hidden">
    <img class="ic-img" alt="" style="display:block;max-width:100%">
  </div>
  <div class="ic-error text-danger small mt-2"></div>
  <p class="small text-muted my-2">${L('photo_crop_hint', 'Move and zoom the photo so the highlighted frame shows the hold color.')}</p>
  <div class="d-flex flex-wrap gap-2">
    <div class="btn-group" role="group">
      <button type="button" class="btn btn-outline-secondary" data-ic="zoom-out" title="${L('zoom_out', 'Zoom out')}"><i class="bi bi-zoom-out"></i></button>
      <button type="button" class="btn btn-outline-secondary" data-ic="zoom-in" title="${L('zoom_in', 'Zoom in')}"><i class="bi bi-zoom-in"></i></button>
      <button type="button" class="btn btn-outline-secondary" data-ic="rotate" title="${L('rotate', 'Rotate')}"><i class="bi bi-arrow-clockwise"></i></button>
    </div>
    <div class="ms-auto d-flex gap-2">
      <button type="button" class="btn btn-secondary" data-ic="cancel">${L('cancel', 'Cancel')}</button>
      <button type="button" class="btn btn-success" data-ic="use" disabled>${L('photo_use', 'Use')}</button>
    </div>
  </div>
</div>`;
  }

  async function open({ container, file, aspectRatio = 9 / 4, outputWidth = 180, outputHeight = 80, enhance = false }) {
    container.innerHTML = template();
    const q = sel => container.querySelector(sel);
    const img = q('.ic-img');
    let cropper = null;
    let sourceUrl = null;

    const cleanup = () => {
      if (cropper) cropper.destroy();
      if (sourceUrl) URL.revokeObjectURL(sourceUrl);
      container.innerHTML = '';
    };

    return new Promise(resolve => {
      const finish = result => { cleanup(); resolve(result); };
      q('[data-ic=cancel]').addEventListener('click', () => finish(null));
      q('[data-ic=zoom-in]').addEventListener('click', () => cropper && cropper.zoom(0.2));
      q('[data-ic=zoom-out]').addEventListener('click', () => cropper && cropper.zoom(-0.2));
      q('[data-ic=rotate]').addEventListener('click', () => cropper && cropper.rotate(90));
      q('[data-ic=use]').addEventListener('click', async () => {
        if (!cropper) return;
        const canvas = cropper.getCroppedCanvas({ width: outputWidth, height: outputHeight,
          fillColor: '#ffffff', imageSmoothingEnabled: true, imageSmoothingQuality: 'high' });
        if (enhance) enhanceCanvas(canvas);
        let blob = await canvasToBlob(canvas, 'image/webp', 0.85);
        // browsers that cannot encode WebP silently return PNG
        if (!blob || blob.type !== 'image/webp') blob = await canvasToBlob(canvas, 'image/jpeg', 0.9);
        finish({ blob, canvas });
      });

      (async () => {
        try {
          await loadCropper();
          sourceUrl = await prepareSource(file);
          await loadImage(img, sourceUrl);
          cropper = new Cropper(img, {
            aspectRatio, viewMode: 1, dragMode: 'move', autoCropArea: 0.85,
            cropBoxMovable: false, cropBoxResizable: false, toggleDragModeOnDblclick: false,
            guides: false, center: false, background: false, restore: false, checkOrientation: false,
            ready() { q('[data-ic=use]').disabled = false; },
          });
        } catch (e) {
          console.error(e);
          q('.ic-error').textContent = tr('photo_load_error', 'This photo could not be opened.');
        }
      })();
    });
  }

  // Representative color of a crop: the most common color bucket, favouring saturated pixels
  // so a colored hold wins over grey/white wall around it. Returns '#rrggbb'.
  function dominantColor(canvas) {
    const { data } = canvas.getContext('2d').getImageData(0, 0, canvas.width, canvas.height);
    const buckets = new Map();
    for (let i = 0; i < data.length; i += 4) {
      const r = data[i], g = data[i + 1], b = data[i + 2];
      const max = Math.max(r, g, b), min = Math.min(r, g, b);
      const weight = 1 + 3 * (max ? (max - min) / max : 0);
      const key = (r >> 5) << 6 | (g >> 5) << 3 | (b >> 5);
      const e = buckets.get(key) || { w: 0, r: 0, g: 0, b: 0 };
      e.w += weight; e.r += r * weight; e.g += g * weight; e.b += b * weight;
      buckets.set(key, e);
    }
    let best = null;
    buckets.forEach(e => { if (!best || e.w > best.w) best = e; });
    if (!best) return '#cccccc';
    const hex = v => Math.round(v / best.w).toString(16).padStart(2, '0');
    return '#' + hex(best.r) + hex(best.g) + hex(best.b);
  }

  return { open, dominantColor, load: loadCropper };
})();
