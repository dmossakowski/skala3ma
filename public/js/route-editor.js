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
  // route color photo: id = saved swatch, blob/url = new crop uploaded on save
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

  function template() {
    const fallback = { line: 'Line', grade: 'Grade', route_name: 'Name', color: 'Color', solid: 'solid', marble: 'marble',
      route_opened_by: 'Opened by', route_opened_date: 'Date', notes: 'Notes', route_removed: 'Removed from the gym',
      route_removed_date: 'Removed date', route_takedown_planned: 'Scheduled for takedown', cancel: 'Cancel', save: 'Save',
      photo: 'Photo', photo_take: 'Take photo', photo_choose: 'Choose photo', photo_remove: 'Remove photo',
      photo_hint: 'A close-up photo of a hold shows the real color and texture.',
      photo_color_fallback: 'The photo is shown when set; this color is the backup.' };
    const L = key => esc(t(key, fallback[key]));
    return `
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
                  <input id="f_color1" type="color" class="form-control form-control-color" style="width:3.5rem;height:2.5rem">
                  <input id="f_color2" type="color" class="form-control form-control-color" style="width:3.5rem;height:2.5rem">
                </div>
              </div>
              <div id="f_color_fallback_hint" class="form-text d-none">${L('photo_color_fallback')}</div>
            </div>
            <div id="f_pane_photo" role="tabpanel" class="d-none">
              <div class="d-flex flex-wrap align-items-center gap-3">
                <span id="f_photo_preview" style="line-height:0;cursor:pointer"></span>
                <div class="d-flex flex-wrap gap-2">
                  <button type="button" id="f_photo_take" class="btn btn-outline-primary d-none"><i class="bi bi-camera"></i> ${L('photo_take')}</button>
                  <button type="button" id="f_photo_choose" class="btn btn-outline-primary"><i class="bi bi-image"></i> ${L('photo_choose')}</button>
                  <button type="button" id="f_photo_remove" class="btn btn-outline-danger d-none" title="${L('photo_remove')}" aria-label="${L('photo_remove')}"><i class="bi bi-trash"></i></button>
                </div>
              </div>
              <input type="file" id="f_photo_camera" accept="image/*" capture="environment" class="d-none">
              <input type="file" id="f_photo_file" accept="image/*" class="d-none">
              <div class="form-text">${L('photo_hint')}</div>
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
          <div class="col-7 d-flex align-items-end">
            <div class="form-check form-switch mb-2">
              <input class="form-check-input" type="checkbox" role="switch" id="f_removed">
              <label class="form-check-label" for="f_removed">${L('route_removed')}</label>
            </div>
          </div>
          <div class="col-5">
            <label class="form-label" for="f_removed_date">${L('route_removed_date')}</label>
            <input id="f_removed_date" type="date" class="form-control" disabled>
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
        const route = formRoute();
        if (photo.blob) {
          photo.id = await uploadSwatch(photo.blob);
          setPhoto({ id: photo.id });
          route.color_img = photo.id;
        }
        await saveOne(route);
        modal.hide();
        showAlert('routes_saved', 'success');
      } catch (err) {
        console.error(err);
        $('modalError').textContent = t('error5315', 'Error saving');
      } finally { btn.disabled = false; }
    });
    $('modalDeleteBtn').addEventListener('click', () => { if (current) toggleRemoved(current); });
    ['f_color1', 'f_color2', 'f_mod_solid', 'f_mod_marble', 'f_grade'].forEach(id => $(id).addEventListener('input', updateColorUi));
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
    $('f_removed').addEventListener('change', e => {
      $('f_removed_date').disabled = !e.target.checked;
      if (e.target.checked && !$('f_removed_date').value) $('f_removed_date').value = today();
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
  }

  async function uploadSwatch(blob) {
    const fd = new FormData();
    fd.append('file', blob, blob.type === 'image/webp' ? 'swatch.webp' : 'swatch.jpg');
    const res = await apiFetch(`/api1/gym/${cfg.gymid}/routes/swatch`, { method: 'POST', body: fd });
    if (res.status === 401) { window.location.assign('/loginchoice'); throw new Error('unauthorized'); }
    if (!res.ok) throw new Error('HTTP ' + res.status);
    return (await res.json()).img_id;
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
      const result = await ImageCropper.open({ container: panel, file, aspectRatio: 9 / 4, outputWidth: 180, outputHeight: 80, enhance: true });
      if (result) {
        $('f_color1').value = ImageCropper.dominantColor(result.canvas);
        setPhoto({ blob: result.blob });
      }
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

  // the tabs only switch what is being edited; a photo, when set, is always what gets shown
  function showColorTab(tab) {
    ['color', 'photo'].forEach(name => {
      const active = name === tab;
      $('f_tab_' + name).classList.toggle('active', active);
      $('f_tab_' + name).setAttribute('aria-selected', active);
      $('f_pane_' + name).classList.toggle('d-none', !active);
    });
  }

  function updateColorUi() {
    const marble = $('f_mod_marble').checked;
    const hasPhoto = !!(photo.url || photo.id);
    $('f_color2').classList.toggle('d-none', !marble);
    const colors = { color_modifier: marble ? 'marble' : 'solid', color1: $('f_color1').value, color2: $('f_color2').value,
      grade: $('f_grade').value };
    $('modalSwatch').innerHTML = swatch({ ...colors, color_img: photo.url || photo.id }, '90px', '40px');
    $('f_color_preview').innerHTML = swatch(colors, '90px', '40px');
    $('f_photo_preview').innerHTML = hasPhoto ? swatch({ ...colors, color_img: photo.url || photo.id }, '90px', '40px')
      : '<div class="d-flex align-items-center justify-content-center text-muted rounded" '
        + 'style="width:90px;height:40px;border:2px dashed #adb5bd"><i class="bi bi-camera fs-5"></i></div>';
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
    const removeLabel = t('route_removed', 'Removed from the gym');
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
    $('f_openedby').value = base.openedby ?? '';
    $('f_opendate').value = base.opendate ?? '';
    $('f_notes').value = base.notes ?? '';
    $('f_removed').checked = !!base.removed;
    $('f_removed_date').value = base.removed_date ?? '';
    $('f_removed_date').disabled = !base.removed;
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
      removed: $('f_removed').checked, removed_date: $('f_removed').checked ? ($('f_removed_date').value || today()) : '',
      takedown_planned: $('f_takedown_planned').checked,
    };
  }

  // marks the route as removed from the gym (kept in the routeset for competitions and activity history), or restores it
  async function toggleRemoved(r) {
    const removing = !r.removed;
    const label = removing ? t('route_removed', 'Removed from the gym') : t('route_restore', 'Back in the gym');
    if (!confirm(`${label}: ${r.line ? t('line', 'Line') + ' ' + r.line + ' · ' : ''}${r.name || ''}?`)) return;
    try {
      await saveOne({ ...pick(r), removed: removing, removed_date: removing ? today() : '' });
      if (modal) modal.hide();
      showAlert('routes_saved', 'success');
    } catch (e) { console.error(e); showAlert(t('error5315', 'Error saving'), 'danger'); }
  }

  return {
    init(options) { cfg = { ...cfg, ...options }; },
    open, toggleRemoved, swatch,
  };
})();
