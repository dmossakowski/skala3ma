// Shared route edit dialog (gym routes editor, routes table). Saves via /api1/gym/<gymid>/<routesid>/saveone.
// Needs bootstrap, skala3ma-utils.js (apiFetch, getColorSVGDiv, getTranslation, showAlert), image-cropper.js.
// Usage: RouteEditor.init({gymid, routesid, onSaved: routes => ...}); RouteEditor.open(route) / RouteEditor.open(null, after)
window.RouteEditor = (function () {
  const GRADES = ['?','1','2','3','4a','4b','4c','5a','5a+','5b','5b+','5c','5c+','6a','6a+','6b','6b+',
                  '6c','6c+','7a','7a+','7b','7b+','7c','7c+','8a','8a+','8b','8b+','8c','8c+','9a','9a+','9b','9b+','9c'];
  const FIELDS = ['id','routenum','line','color1','color2','colorfr','color_modifier','color_img','grade','name','openedby','opendate','notes','removed','removed_date','takedown_planned'];

  let cfg = { gymid: '', routesid: '', onSaved: () => {} };
  let current = null;
  let modal = null;
  let confirmModal = null;
  // the route waiting in the remove/restore confirmation
  let pending = null;
  // route photo (independent of the colors): id = saved swatch, blob/url = new crop uploaded after saving
  let photo = { id: '', blob: null, url: null };
  let cropping = false;
  const $ = id => document.getElementById(id);

  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  // getTranslation returns the key itself when the language pack lacks it
  const t = (key, fallback) => { const v = getTranslation(key); return v && v !== key ? v : fallback; };
  const safeColor = c => /^#[0-9a-fA-F]{6}$/.test(c || '') ? c : '#cccccc';
  // same route color image as the routes table
  const swatch = (r, w = '70px', h = '32px') =>
    getColorSVGDiv(safeColor(r.color1), safeColor(r.color2 || r.color1), r.color_modifier, w, h, r.grade || '?', r.color_img);
  // only route fields go to saveone (table rows carry extra data such as ratings)
  const pick = r => ({ ...Object.fromEntries(FIELDS.map(f => [f, r[f] ?? ''])), removed: !!r.removed, takedown_planned: !!r.takedown_planned });
  const today = () => new Date().toLocaleDateString('en-CA');

  // common climbing hold colors for the color picker
  const PRESETS = ['#d32f2f', '#f57c00', '#fbc02d', '#8bc34a', '#2e7d32', '#00acc1', '#1565c0', '#7b1fa2',
                   '#ec407a', '#795548', '#212121', '#9e9e9e', '#ffffff'];
  // the field being edited by the picker (f_color1 / f_color2), null when closed
  let pickTarget = null;

  function hexToHsl(hex) {
    const n = parseInt(hex.slice(1), 16);
    const r = (n >> 16 & 255) / 255, g = (n >> 8 & 255) / 255, b = (n & 255) / 255;
    const max = Math.max(r, g, b), min = Math.min(r, g, b), d = max - min;
    const l = (max + min) / 2;
    if (!d) return [0, 0, Math.round(l * 100)];
    const s = d / (1 - Math.abs(2 * l - 1));
    const h = max === r ? ((g - b) / d + 6) % 6 : max === g ? (b - r) / d + 2 : (r - g) / d + 4;
    return [Math.round(h * 60), Math.round(s * 100), Math.round(l * 100)];
  }

  function hslToHex(h, s, l) {
    s /= 100; l /= 100;
    const a = s * Math.min(l, 1 - l);
    const f = n => { const k = (n + h / 30) % 12; return l - a * Math.max(-1, Math.min(k - 3, 9 - k, 1)); };
    return '#' + [f(0), f(8), f(4)].map(v => Math.round(v * 255).toString(16).padStart(2, '0')).join('');
  }

  function template() {
    const fallback = { line: 'Line', grade: 'Grade', route_name: 'Name', color: 'Color', solid: 'solid', marble: 'marble',
      route_opened_by: 'Opened by', route_opened_date: 'Date', notes: 'Notes',
      route_removed_date: 'Removed date', route_takedown_planned: 'Scheduled for takedown', cancel: 'Cancel', save: 'Save',
      photo: 'Photo', photo_take: 'Camera', photo_choose: 'Gallery', photo_remove: 'Remove photo',
      photo_color_fallback: 'The photo is shown when set; this color is the backup.',
      pick_from_photo: 'Tap the photo to pick a color', pick_from_screen: 'Pick a color from the screen' };
    const L = key => esc(t(key, fallback[key]));
    return `
<style>
  .re-color-btn { width:3.5rem; height:2.5rem; }
  .re-color-btn.active { outline:3px solid var(--bs-primary); outline-offset:2px; }
  .re-preset { width:2rem; height:2rem; border-radius:50%; }
  .re-slider { height:1.5rem; border-radius:.75rem; margin-bottom:.5rem; }
  .re-slider::-webkit-slider-runnable-track { background:transparent; }
  .re-slider::-moz-range-track { background:transparent; }
</style>
<div class="modal fade" id="routeModal" tabindex="-1" aria-hidden="true">
  <div class="modal-dialog modal-fullscreen-sm-down modal-dialog-scrollable">
    <form id="routeForm" class="modal-content" novalidate>
      <div class="modal-header">
        <span id="modalSwatch" class="me-2" style="flex-shrink:0;line-height:0"></span>
        <h5 class="modal-title" id="modalTitle"></h5>
        <button type="button" class="btn-close" data-bs-dismiss="modal" aria-label="Close"></button>
      </div>
      <div class="modal-body">
        <input type="hidden" id="f_id">
        <input type="hidden" id="f_routenum">
        <div id="routeCropPanel" class="d-none"></div>
        <div id="routeFields" class="row g-3">
          <div class="col-6">
            <label class="form-label" for="f_line">${L('line')}</label>
            <input id="f_line" type="text" inputmode="numeric" class="form-control form-control-lg">
          </div>
          <div class="col-6">
            <label class="form-label" for="f_grade">${L('grade')}</label>
            <select id="f_grade" class="form-select form-select-lg"></select>
          </div>
          <div class="col-12">
            <label class="form-label" for="f_name">${L('route_name')}</label>
            <input id="f_name" type="text" class="form-control">
          </div>
          <div class="col-12" id="f_color_section">
            <ul class="nav nav-tabs mb-3" role="tablist">
              <li class="nav-item" role="presentation">
                <button type="button" class="nav-link" id="f_tab_color" data-tab="color" role="tab"><i class="bi bi-palette"></i> ${L('color')}</button>
              </li>
              <li class="nav-item" role="presentation">
                <button type="button" class="nav-link" id="f_tab_photo" data-tab="photo" role="tab"><i class="bi bi-camera"></i> ${L('photo')}</button>
              </li>
            </ul>
            <div id="f_pane_color" role="tabpanel">
              <div class="d-flex flex-wrap align-items-center gap-3">
                <span id="f_color_preview" style="line-height:0"></span>
                <div class="btn-group" role="group">
                  <input type="radio" class="btn-check" name="f_modifier" id="f_mod_solid" value="solid">
                  <label class="btn btn-outline-secondary" for="f_mod_solid">${L('solid')}</label>
                  <input type="radio" class="btn-check" name="f_modifier" id="f_mod_marble" value="marble">
                  <label class="btn btn-outline-secondary" for="f_mod_marble">${L('marble')}</label>
                </div>
                <div class="d-flex gap-2">
                  <input id="f_color1" type="hidden">
                  <input id="f_color2" type="hidden">
                  <button type="button" id="f_color1_btn" data-target="f_color1" class="btn border re-color-btn" aria-label="${L('color')} 1"></button>
                  <button type="button" id="f_color2_btn" data-target="f_color2" class="btn border re-color-btn" aria-label="${L('color')} 2"></button>
                </div>
              </div>
              <div id="f_picker" class="border rounded p-2 mt-2 d-none">
                <div id="f_pick_photo" class="mb-2 d-none">
                  <canvas id="f_pick_canvas" width="180" height="180" class="rounded border d-block"
                    style="width:100%;max-width:180px;cursor:crosshair;touch-action:none"></canvas>
                  <div class="form-text">${L('pick_from_photo')}</div>
                </div>
                <div class="d-flex flex-wrap gap-2 mb-2">
                  ${PRESETS.map(c => `<button type="button" class="btn border p-0 re-preset" data-color="${c}" style="background:${c}" aria-label="${c}"></button>`).join('')}
                </div>
                <input type="range" id="f_pick_h" class="form-range re-slider" min="0" max="360" aria-label="hue">
                <input type="range" id="f_pick_s" class="form-range re-slider" min="0" max="100" aria-label="saturation">
                <input type="range" id="f_pick_l" class="form-range re-slider" min="0" max="100" aria-label="lightness">
                <div class="d-flex align-items-center gap-2">
                  <input type="text" id="f_pick_hex" class="form-control form-control-sm font-monospace" style="max-width:7rem" maxlength="7" autocomplete="off" spellcheck="false">
                  <button type="button" id="f_pick_eyedropper" class="btn btn-sm btn-outline-secondary d-none" title="${L('pick_from_screen')}" aria-label="${L('pick_from_screen')}"><i class="bi bi-eyedropper"></i></button>
                  <button type="button" id="f_pick_done" class="btn btn-sm btn-outline-secondary ms-auto"><i class="bi bi-check-lg"></i></button>
                </div>
              </div>
              <div id="f_color_fallback_hint" class="form-text d-none">${L('photo_color_fallback')}</div>
            </div>
            <div id="f_pane_photo" role="tabpanel" class="d-none">
              <div class="d-flex flex-wrap align-items-center gap-3">
                <div class="d-flex align-items-center gap-2">
                  <span id="f_photo_preview" style="line-height:0;cursor:pointer"></span>
                  <button type="button" id="f_photo_remove" class="btn btn-outline-danger d-none" title="${L('photo_remove')}" aria-label="${L('photo_remove')}"><i class="bi bi-trash"></i></button>
                </div>
                <div class="d-flex gap-2">
                  <button type="button" id="f_photo_take" class="btn btn-outline-primary d-none"><i class="bi bi-camera"></i> ${L('photo_take')}</button>
                  <button type="button" id="f_photo_choose" class="btn btn-outline-primary"><i class="bi bi-image"></i> ${L('photo_choose')}</button>
                </div>
              </div>
              <input type="file" id="f_photo_camera" accept="image/*" capture="environment" class="d-none">
              <input type="file" id="f_photo_file" accept="image/*" class="d-none">
            </div>
          </div>
          <div class="col-7">
            <label class="form-label" for="f_openedby">${L('route_opened_by')}</label>
            <input id="f_openedby" type="text" class="form-control">
          </div>
          <div class="col-5">
            <label class="form-label" for="f_opendate">${L('route_opened_date')}</label>
            <input id="f_opendate" type="date" class="form-control">
          </div>
          <div class="col-12">
            <label class="form-label" for="f_notes">${L('notes')}</label>
            <textarea id="f_notes" rows="2" class="form-control"></textarea>
          </div>
          <div class="col-5" id="f_removed_section">
            <label class="form-label" for="f_removed_date">${L('route_removed_date')}</label>
            <input id="f_removed_date" type="date" class="form-control">
          </div>
          <div class="col-12">
            <div class="form-check form-switch mb-0">
              <input class="form-check-input" type="checkbox" role="switch" id="f_takedown_planned">
              <label class="form-check-label" for="f_takedown_planned">${L('route_takedown_planned')}</label>
            </div>
          </div>
        </div>
        <div id="modalError" class="text-danger mt-3"></div>
      </div>
      <div class="modal-footer" id="routeModalFooter">
        <button id="modalDeleteBtn" type="button" class="btn btn-outline-danger me-auto"></button>
        <button type="button" class="btn btn-secondary" data-bs-dismiss="modal">${L('cancel')}</button>
        <button id="modalSaveBtn" type="submit" class="btn btn-success">${L('save')}</button>
      </div>
    </form>
  </div>
</div>`;
  }

  // the dialog is built on first use, after the page's translations are loaded
  function ensureModal() {
    if (modal) return;
    document.body.insertAdjacentHTML('beforeend', template());
    modal = bootstrap.Modal.getOrCreateInstance($('routeModal'));

    $('routeForm').addEventListener('submit', async e => {
      e.preventDefault();
      const btn = $('modalSaveBtn');
      btn.disabled = true;
      try {
        await saveRoute(formRoute());
        modal.hide();
        showAlert('routes_saved', 'success');
      } catch (err) {
        console.error(err);
        $('modalError').textContent = t('error5315', 'Error saving');
      } finally { btn.disabled = false; }
    });
    $('modalDeleteBtn').addEventListener('click', () => { if (current) toggleRemoved(current); });
    ['f_mod_solid', 'f_mod_marble', 'f_grade'].forEach(id => $(id).addEventListener('input', updateColorUi));
    ['f_color1_btn', 'f_color2_btn'].forEach(id => $(id).addEventListener('click', e => togglePicker(e.currentTarget.dataset.target)));
    $('f_picker').querySelectorAll('.re-preset').forEach(b => b.addEventListener('click', () => setPicked(b.dataset.color)));
    ['f_pick_h', 'f_pick_s', 'f_pick_l'].forEach(id => $(id).addEventListener('input', fromSliders));
    $('f_pick_hex').addEventListener('input', e => {
      const v = e.target.value.trim();
      const hex = v.startsWith('#') ? v : '#' + v;
      if (/^#[0-9a-fA-F]{6}$/.test(hex)) {
        $(pickTarget).value = hex.toLowerCase();
        const [h, s, l] = hexToHsl(hex);
        $('f_pick_h').value = h; $('f_pick_s').value = s; $('f_pick_l').value = l;
        paintSliders(h, s, l);
        updateColorUi();
      }
    });
    $('f_pick_done').addEventListener('click', () => togglePicker(pickTarget));
    const cv = $('f_pick_canvas');
    cv.addEventListener('pointerdown', e => { cv.setPointerCapture(e.pointerId); sampleAt(e); });
    cv.addEventListener('pointermove', e => { if (cv.hasPointerCapture(e.pointerId)) sampleAt(e); });
    if (window.EyeDropper) {
      $('f_pick_eyedropper').classList.remove('d-none');
      $('f_pick_eyedropper').addEventListener('click', async () => {
        try { setPicked((await new EyeDropper().open()).sRGBHex); } catch (_) { /* cancelled */ }
      });
    }
    const coarse = window.matchMedia && window.matchMedia('(pointer: coarse)').matches;
    $('f_photo_take').classList.toggle('d-none', !coarse);
    $('f_photo_take').addEventListener('click', () => $('f_photo_camera').click());
    $('f_photo_choose').addEventListener('click', () => $('f_photo_file').click());
    $('f_photo_preview').addEventListener('click', () => $(coarse ? 'f_photo_camera' : 'f_photo_file').click());
    ['f_tab_color', 'f_tab_photo'].forEach(id => $(id).addEventListener('click', e => showColorTab(e.currentTarget.dataset.tab)));
    $('f_photo_remove').addEventListener('click', () => setPhoto({ id: '' }));
    ['f_photo_camera', 'f_photo_file'].forEach(id => $(id).addEventListener('change', e => {
      const file = e.target.files && e.target.files[0];
      e.target.value = '';
      if (file) cropPhoto(file);
    }));
    const section = $('f_color_section');
    section.addEventListener('dragover', e => { e.preventDefault(); section.classList.add('bg-light'); });
    section.addEventListener('dragleave', () => section.classList.remove('bg-light'));
    section.addEventListener('drop', e => {
      e.preventDefault();
      section.classList.remove('bg-light');
      const file = [...(e.dataTransfer.files || [])].find(f => f.type.startsWith('image/'));
      if (file) { showColorTab('photo'); cropPhoto(file); }
    });
    $('routeModal').addEventListener('hidden.bs.modal', () => {
      const cancel = $('routeCropPanel').querySelector('[data-ic=cancel]');
      if (cancel) cancel.click();
      setPhoto({ id: '' });
    });
  }

  async function saveOne(route) {
    // saveone does json.loads(request.get_json()), so the body must be a JSON-encoded string
    const res = await apiFetch(`/api1/gym/${cfg.gymid}/${cfg.routesid}/saveone`, {
      method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(JSON.stringify(route)) });
    if (res.status === 401) { window.location.assign('/loginchoice'); throw new Error('unauthorized'); }
    if (!res.ok) throw new Error('HTTP ' + res.status);
    const data = await res.json();
    cfg.onSaved(data.routes || []);
    return data;
  }

  // the photo is stored by route id (replacing the previous one), so it is uploaded once the route is saved
  async function uploadSwatch(routeId, blob) {
    const fd = new FormData();
    fd.append('file', blob, blob.type === 'image/webp' ? 'swatch.webp' : 'swatch.jpg');
    const res = await apiFetch(`/api1/gym/${cfg.gymid}/${cfg.routesid}/${encodeURIComponent(routeId)}/swatch`, { method: 'POST', body: fd });
    if (res.status === 401) { window.location.assign('/loginchoice'); throw new Error('unauthorized'); }
    if (!res.ok) throw new Error('HTTP ' + res.status);
    const data = await res.json();
    const saved = (data.routes || []).find(r => r.id === routeId);
    // the file name stays the same, so images already shown on this page must be reloaded
    if (saved && saved.color_img) bustSwatchCache(saved.color_img);
    cfg.onSaved(data.routes || []);
  }

  // saves the form route, then uploads a new photo if one was cropped
  async function saveRoute(route) {
    const blob = photo.blob;
    // keeps the current photo until the new one is uploaded (saveone cannot set a new one)
    if (blob) route.color_img = current?.color_img || '';
    const data = await saveOne(route);
    if (blob) await uploadSwatch(data.saved_id || route.id, blob);
  }

  // id = saved swatch id ('' = none); blob = new unsaved crop
  function setPhoto({ id = '', blob = null }) {
    if (photo.url) URL.revokeObjectURL(photo.url);
    photo = { id: blob ? '' : id, blob, url: blob ? URL.createObjectURL(blob) : null };
    if ($('f_photo_remove')) updateColorUi();
  }

  async function cropPhoto(file) {
    if (cropping) return;
    cropping = true;
    const panel = $('routeCropPanel');
    ['routeFields', 'routeModalFooter'].forEach(id => $(id).classList.add('d-none'));
    panel.classList.remove('d-none');
    try {
      const result = await ImageCropper.open({ container: panel, file, aspectRatio: 1, outputWidth: 360, outputHeight: 360, enhance: true });
      if (result) setPhoto({ blob: result.blob });
    } finally {
      cropping = false;
      panel.classList.add('d-none');
      ['routeFields', 'routeModalFooter'].forEach(id => $(id).classList.remove('d-none'));
    }
  }

  function fillGrades(value) {
    const opts = GRADES.includes(value) || !value ? GRADES : [value, ...GRADES];
    $('f_grade').innerHTML = opts.map(g => `<option value="${esc(g)}">${esc(g)}</option>`).join('');
    $('f_grade').value = value || '?';
  }

  // the tabs only switch what is being edited; colors and photo are saved independently
  function showColorTab(tab) {
    ['color', 'photo'].forEach(name => {
      const active = name === tab;
      $('f_tab_' + name).classList.toggle('active', active);
      $('f_tab_' + name).setAttribute('aria-selected', active);
      $('f_pane_' + name).classList.toggle('d-none', !active);
    });
  }

  function paintSliders(h, s, l) {
    $('f_pick_h').style.background = 'linear-gradient(to right,#f00,#ff0,#0f0,#0ff,#00f,#f0f,#f00)';
    $('f_pick_s').style.background = `linear-gradient(to right,${hslToHex(h, 0, l)},${hslToHex(h, 100, l)})`;
    $('f_pick_l').style.background = `linear-gradient(to right,#000,${hslToHex(h, s, 50)},#fff)`;
  }

  // moves the sliders to the target's current color
  function syncPicker() {
    if (!pickTarget) return;
    const hex = safeColor($(pickTarget).value);
    const [h, s, l] = hexToHsl(hex);
    $('f_pick_h').value = h; $('f_pick_s').value = s; $('f_pick_l').value = l;
    $('f_pick_hex').value = hex;
    paintSliders(h, s, l);
  }

  function fromSliders() {
    const [h, s, l] = ['h', 's', 'l'].map(k => Number($('f_pick_' + k).value));
    const hex = hslToHex(h, s, l);
    $(pickTarget).value = hex;
    $('f_pick_hex').value = hex;
    paintSliders(h, s, l);
    updateColorUi();
  }

  function setPicked(hex) {
    $(pickTarget).value = hex.toLowerCase();
    syncPicker();
    updateColorUi();
  }

  // the swatch photo shown in the picker for tap-to-pick; src = what is drawn on the canvas
  let pickPhoto = { src: '', img: null };

  function photoSrc() {
    if (photo.url) return photo.url;
    return swatchUrl(photo.id);
  }

  function drawPickPhoto(mark) {
    const cv = $('f_pick_canvas'), ctx = cv.getContext('2d', { willReadFrequently: true });
    ctx.drawImage(pickPhoto.img, 0, 0);
    if (!mark) return;
    ctx.lineWidth = 2;
    ['#000', '#fff'].forEach((c, i) => {
      ctx.strokeStyle = c;
      ctx.beginPath(); ctx.arc(mark.x, mark.y, 6 - i * 2, 0, 2 * Math.PI); ctx.stroke();
    });
  }

  // shows the route photo in the picker when there is one
  function loadPickPhoto() {
    const src = photoSrc();
    if (src === pickPhoto.src) return;
    pickPhoto = { src, img: null };
    $('f_pick_photo').classList.add('d-none');
    if (!src) return;
    const img = new Image();
    img.onload = () => {
      if (pickPhoto.src !== src) return;
      pickPhoto.img = img;
      // older swatches are 180x80, newer ones square
      $('f_pick_canvas').width = img.naturalWidth;
      $('f_pick_canvas').height = img.naturalHeight;
      drawPickPhoto();
      $('f_pick_photo').classList.remove('d-none');
    };
    img.src = src;
  }

  // averages a 3x3 area so single noisy pixels don't decide the color
  function sampleAt(e) {
    if (!pickPhoto.img || !pickTarget) return;
    const cv = $('f_pick_canvas'), rect = cv.getBoundingClientRect();
    const x = Math.max(1, Math.min(cv.width - 2, Math.round((e.clientX - rect.left) * cv.width / rect.width)));
    const y = Math.max(1, Math.min(cv.height - 2, Math.round((e.clientY - rect.top) * cv.height / rect.height)));
    drawPickPhoto();
    const d = cv.getContext('2d', { willReadFrequently: true }).getImageData(x - 1, y - 1, 3, 3).data;
    const avg = [0, 1, 2].map(c => { let s = 0; for (let i = c; i < d.length; i += 4) s += d[i]; return Math.round(s / 9); });
    setPicked('#' + avg.map(v => v.toString(16).padStart(2, '0')).join(''));
    drawPickPhoto({ x, y });
  }

  function togglePicker(target) {
    pickTarget = pickTarget === target ? null : target;
    $('f_picker').classList.toggle('d-none', !pickTarget);
    if (pickTarget) loadPickPhoto();
    syncPicker();
    updateColorUi();
  }

  function updateColorUi() {
    const marble = $('f_mod_marble').checked;
    const hasPhoto = !!photoSrc();
    if (!marble && pickTarget === 'f_color2') togglePicker('f_color2');
    if (pickTarget) loadPickPhoto();
    $('f_color2_btn').classList.toggle('d-none', !marble);
    ['f_color1', 'f_color2'].forEach(id => {
      $(id + '_btn').style.background = safeColor($(id).value);
      $(id + '_btn').classList.toggle('active', pickTarget === id);
    });
    const colors = { color_modifier: marble ? 'marble' : 'solid', color1: $('f_color1').value, color2: $('f_color2').value,
      grade: $('f_grade').value };
    const src = photoSrc();
    const img = size => `<img src="${esc(src)}" alt="" width="${size}" height="${size}" class="rounded border d-block" style="object-fit:cover">`;
    $('modalSwatch').innerHTML = `<span class="d-flex align-items-center gap-2">${src ? img(40) : ''}${swatch(colors, '90px', '40px')}</span>`;
    $('f_color_preview').innerHTML = swatch(colors, '90px', '40px');
    $('f_photo_preview').innerHTML = src ? img(90)
      : '<div class="d-flex align-items-center justify-content-center text-muted rounded" '
        + 'style="width:90px;height:90px;border:2px dashed #adb5bd"><i class="bi bi-camera fs-3"></i></div>';
    $('f_photo_remove').classList.toggle('d-none', !hasPhoto);
    $('f_color_fallback_hint').classList.toggle('d-none', !hasPhoto);
  }

  // route = existing route to edit; after = insert a new route after this one (null = start of list)
  function open(route, after) {
    ensureModal();
    const isNew = !route;
    current = route || null;
    // new routes start blank; only the position comes from `after`
    const base = route || {
      id: '',
      routenum: String((after ? Number(after.routenum) : 0) + 0.5),
      line: '', color1: '', color2: '', color_modifier: 'solid', grade: '?', name: '',
      openedby: '', opendate: '', notes: '', removed: false, removed_date: '', takedown_planned: false,
    };
    const removeLabel = t('route_remove', 'Remove from gym');
    const restoreLabel = t('route_restore', 'Back in the gym');
    $('modalTitle').textContent = isNew ? t('add', 'Add') : `#${base.routenum} ${base.name || ''}`;
    $('f_id').value = base.id || '';
    $('f_routenum').value = base.routenum;
    $('f_line').value = base.line ?? '';
    fillGrades(base.grade);
    $('f_name').value = base.name ?? '';
    $('f_color1').value = safeColor(base.color1);
    $('f_color2').value = safeColor(base.color2 || base.color1);
    $(base.color_modifier === 'marble' ? 'f_mod_marble' : 'f_mod_solid').checked = true;
    pickTarget = null;
    $('f_picker').classList.add('d-none');
    $('f_openedby').value = base.openedby ?? '';
    $('f_opendate').value = base.opendate ?? '';
    $('f_notes').value = base.notes ?? '';
    $('f_removed_section').classList.toggle('d-none', !base.removed);
    $('f_removed_date').value = base.removed_date ?? '';
    $('f_removed_date').max = today();
    $('f_takedown_planned').checked = !!base.takedown_planned;
    const del = $('modalDeleteBtn');
    del.classList.toggle('d-none', isNew);
    del.classList.toggle('btn-outline-danger', !base.removed);
    del.classList.toggle('btn-outline-success', !!base.removed);
    del.title = base.removed ? restoreLabel : removeLabel;
    del.innerHTML = `<i class="bi ${base.removed ? 'bi-arrow-counterclockwise' : 'bi-archive'}"></i> ${esc(base.removed ? restoreLabel : removeLabel)}`;
    $('modalError').textContent = '';
    setPhoto({ id: base.color_img || '' });
    showColorTab(base.color_img ? 'photo' : 'color');
    modal.show();
  }

  function formRoute() {
    const modifier = $('f_mod_marble').checked ? 'marble' : 'solid';
    return {
      id: $('f_id').value, routenum: $('f_routenum').value, line: $('f_line').value.trim(),
      color1: $('f_color1').value, colorfr: $('f_color1').value,
      color2: modifier === 'marble' ? $('f_color2').value : $('f_color1').value,
      color_modifier: modifier, color_img: photo.id, grade: $('f_grade').value, name: $('f_name').value.trim(),
      openedby: $('f_openedby').value.trim(), opendate: $('f_opendate').value, notes: $('f_notes').value.trim(),
      // removal itself is only changed by the remove/restore button; the form can correct the date
      removed: !!current?.removed, removed_date: current?.removed ? $('f_removed_date').value : '',
      takedown_planned: $('f_takedown_planned').checked,
    };
  }

  // the confirmation opens on top of the edit dialog, so it brings its own dimmed background
  // (bootstrap does not stack modal backdrops)
  function ensureConfirm() {
    if (confirmModal) return;
    const L = (key, fallback) => esc(t(key, fallback));
    document.body.insertAdjacentHTML('beforeend', `
<div class="modal fade" id="routeRemoveModal" tabindex="-1" aria-hidden="true" data-bs-backdrop="false"
     style="--bs-modal-zindex:1065;background:rgba(0,0,0,.5)">
  <div class="modal-dialog modal-dialog-centered">
    <form id="routeRemoveForm" class="modal-content" novalidate>
      <div class="modal-header">
        <h5 class="modal-title" id="rmTitle"></h5>
        <button type="button" class="btn-close" data-bs-dismiss="modal" aria-label="Close"></button>
      </div>
      <div class="modal-body">
        <div class="d-flex align-items-center gap-2 mb-3">
          <span id="rmSwatch" style="flex-shrink:0;line-height:0"></span>
          <span id="rmRoute" class="fw-semibold"></span>
        </div>
        <p id="rmText"></p>
        <div id="rmDateSection">
          <label class="form-label" for="rmDate">${L('route_removed_date', 'Removed date')}</label>
          <input id="rmDate" type="date" class="form-control" required>
          <div class="invalid-feedback">${L('route_removed_date_invalid', 'Choose a date between the opening date and today.')}</div>
        </div>
        <div id="rmError" class="text-danger mt-2"></div>
      </div>
      <div class="modal-footer">
        <button type="button" class="btn btn-secondary" data-bs-dismiss="modal">${L('cancel', 'Cancel')}</button>
        <button id="rmConfirmBtn" type="submit" class="btn"></button>
      </div>
    </form>
  </div>
</div>`);
    confirmModal = bootstrap.Modal.getOrCreateInstance($('routeRemoveModal'));
    $('routeRemoveForm').addEventListener('submit', e => { e.preventDefault(); confirmPending(); });
    $('rmDate').addEventListener('input', () => $('rmDate').classList.remove('is-invalid'));
    $('routeRemoveModal').addEventListener('hidden.bs.modal', () => {
      // closing the confirmation resets the page scroll lock that the still open edit dialog needs
      if (pending?.fromEditor && $('routeModal').classList.contains('show')) {
        document.body.classList.add('modal-open');
        $('modalDeleteBtn').focus();
      }
      pending = null;
    });
  }

  const isDate = v => /^\d{4}-\d{2}-\d{2}$/.test(v || '');

  // asks to confirm removing the route from the gym (with the date it came down) or putting it back.
  // removed routes stay in the routeset for competitions and activity history
  function toggleRemoved(r) {
    ensureConfirm();
    const removing = !r.removed;
    // from the edit dialog, the form's unsaved edits are saved together with the removal
    const fromEditor = !!(modal && current === r && $('routeModal').classList.contains('show'));
    const opendate = fromEditor ? $('f_opendate').value : r.opendate;
    pending = { r, removing, fromEditor, opendate: isDate(opendate) && opendate <= today() ? opendate : '' };

    const label = removing ? t('route_remove', 'Remove from gym') : t('route_restore', 'Back in the gym');
    $('rmTitle').textContent = label;
    $('rmSwatch').innerHTML = swatch(r, '70px', '32px');
    $('rmRoute').textContent = [r.line ? `${t('line', 'Line')} ${r.line}` : '', r.name || ''].filter(Boolean).join(' · ');
    $('rmText').textContent = removing
      ? t('route_remove_confirm', 'The route will be hidden from the gym\'s routes. It stays in competitions and climbing history.')
      : t('route_restore_confirm', 'The route will be shown in the gym\'s routes again and its removal date will be cleared.');
    $('rmDateSection').classList.toggle('d-none', !removing);
    $('rmDate').value = today();
    $('rmDate').max = today();
    $('rmDate').min = pending.opendate;
    $('rmDate').classList.remove('is-invalid');
    $('rmError').textContent = '';
    const btn = $('rmConfirmBtn');
    btn.className = `btn ${removing ? 'btn-danger' : 'btn-success'}`;
    btn.innerHTML = `<i class="bi ${removing ? 'bi-archive' : 'bi-arrow-counterclockwise'}"></i> ${esc(label)}`;
    confirmModal.show();
  }

  async function confirmPending() {
    if (!pending) return;
    const { r, removing, fromEditor, opendate } = pending;
    const date = $('rmDate').value;
    if (removing && (!isDate(date) || date > today() || (opendate && date < opendate))) {
      $('rmDate').classList.add('is-invalid');
      return;
    }
    const btn = $('rmConfirmBtn');
    btn.disabled = true;
    try {
      const change = { removed: removing, removed_date: removing ? date : '' };
      if (fromEditor) await saveRoute({ ...formRoute(), ...change });
      else await saveOne({ ...pick(r), ...change });
      pending = null;
      confirmModal.hide();
      if (fromEditor) modal.hide();
      showAlert('routes_saved', 'success');
    } catch (e) {
      console.error(e);
      $('rmError').textContent = t('error5315', 'Error saving');
    } finally { btn.disabled = false; }
  }

  return {
    init(options) { cfg = { ...cfg, ...options }; },
    open, toggleRemoved, swatch,
    GRADES,
  };
})();
