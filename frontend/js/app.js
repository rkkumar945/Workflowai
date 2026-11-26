(() => {
  'use strict';

  // ---------- helpers ----------
  const $ = (s, r = document) => r.querySelector(s);
  const $$ = (s, r = document) => [...r.querySelectorAll(s)];
  const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) =>
    ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const fmt = (iso) => iso ? new Date(iso).toLocaleString([], { dateStyle: 'medium', timeStyle: 'short' }) : '—';
  const pill = (v) => `<span class="pill ${esc(v)}">${esc(v)}</span>`;
  const opts = (list, cur) => list.map((o) => `<option ${o === cur ? 'selected' : ''}>${o}</option>`).join('');
  const STATUSES = ['new', 'contacted', 'qualified', 'won', 'lost'];
  const URGENCIES = ['low', 'medium', 'high'];

  function toast(msg, isError = false) {
    const t = $('#toast');
    t.textContent = msg;
    t.className = 'show' + (isError ? ' error' : '');
    clearTimeout(toast.timer);
    toast.timer = setTimeout(() => { t.className = ''; }, 3200);
  }

  async function api(path, options = {}) {
    const res = await fetch('/api' + path, {
      headers: { 'Content-Type': 'application/json' },
      ...options,
      body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
    });
    if (!res.ok) {
      let msg = res.statusText;
      try {
        const j = await res.json();
        msg = typeof j.detail === 'string' ? j.detail
          : Array.isArray(j.detail) ? j.detail.map((d) => `${(d.loc || []).slice(-1)[0]}: ${d.msg}`).join('; ')
          : JSON.stringify(j.detail);
      } catch (_) { /* keep statusText */ }
      throw new Error(msg);
    }
    return res.status === 204 ? null : res.json();
  }

  const toLocalInput = (d) => {
    const p = (n) => String(n).padStart(2, '0');
    return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}T${p(d.getHours())}:${p(d.getMinutes())}`;
  };

  // ---------- header ----------
  async function refreshHeader() {
    try {
      const [health, biz] = await Promise.all([api('/health'), api('/business')]);
      $('#bizName').textContent = `${biz.name} · ${biz.business_type || 'Business'}`;
      const badge = $('#modeBadge');
      badge.textContent = health.ai_mode === 'ai' ? `AI mode · ${health.model}` : 'Mock mode · no API key';
      badge.className = 'badge' + (health.ai_mode === 'ai' ? ' ai' : '');
    } catch (e) { toast(e.message, true); }
  }

  // ---------- tabs ----------
  const loaders = {
    dashboard: loadDashboard,
    enquiry: async () => {},
    leads: loadLeads,
    reminders: loadReminders,
    business: loadBusiness,
  };
  function showTab(name) {
    if (!loaders[name]) name = 'dashboard';
    $$('.tab').forEach((s) => s.classList.toggle('active', s.id === 'tab-' + name));
    $$('.tabs button').forEach((b) => b.classList.toggle('active', b.dataset.tab === name));
    history.replaceState(null, '', '#' + name);
    loaders[name]().catch((e) => toast(e.message, true));
  }
  $$('.tabs button').forEach((b) => b.addEventListener('click', () => showTab(b.dataset.tab)));

  // ---------- dashboard ----------
  async function loadDashboard() {
    const d = await api('/dashboard');
    const cards = [
      ['Total leads', d.total_leads, ''],
      ['New today', d.new_today, ''],
      ['High urgency', d.by_urgency.high, 'warn'],
      ['Pending reminders', d.pending_reminders, ''],
      ['Overdue reminders', d.overdue_reminders, d.overdue_reminders ? 'danger' : ''],
      ['Total enquiries', d.total_enquiries, ''],
      ['Conversion rate', d.conversion_rate + '%', 'good'],
    ];
    $('#metrics').innerHTML = cards.map(([l, v, c]) =>
      `<div class="metric ${c}"><span>${esc(l)}</span><strong>${esc(v)}</strong></div>`).join('');

    const max = Math.max(1, ...d.enquiries_7d.map((x) => x.count));
    $('#chart7').innerHTML = d.enquiries_7d.map((x) =>
      `<div class="bar-col"><span class="bar-val">${x.count}</span>` +
      `<div class="bar" style="height:${Math.round((x.count / max) * 78)}%"></div>` +
      `<span class="bar-lbl">${esc(x.date.slice(5))}</span></div>`).join('');

    const total = Math.max(1, d.total_leads);
    $('#pipeline').innerHTML = STATUSES.map((s) =>
      `<div class="pipe"><span>${s}</span><div class="track"><div class="fill ${s}" ` +
      `style="width:${(d.by_status[s] / total) * 100}%"></div></div><b>${d.by_status[s]}</b></div>`).join('');

    $('#dashReminders').innerHTML = d.upcoming_reminders.length
      ? `<ul class="list">${d.upcoming_reminders.map((r) =>
        `<li><div>${esc(r.title)}<small>${esc(r.lead_name || 'General task')}</small></div>` +
        `<div>${r.is_overdue ? pill('overdue') : ''}<small>${fmt(r.due_at)}</small></div></li>`).join('')}</ul>`
      : '<p class="muted">No pending reminders. 🎉</p>';

    $('#dashEnquiries').innerHTML = d.recent_enquiries.length
      ? `<ul class="list">${d.recent_enquiries.map((e) =>
        `<li><div>${esc(e.message.slice(0, 90))}${e.message.length > 90 ? '…' : ''}` +
        `<small>${esc(e.lead_name ? 'Lead: ' + e.lead_name : 'No lead')} · ${esc(e.ai_mode)}</small></div>` +
        `<small>${fmt(e.created_at)}</small></li>`).join('')}</ul>`
      : '<p class="muted">No enquiries yet. Try the Enquiry Desk.</p>';
  }

  // ---------- enquiry desk ----------
  const SAMPLES = [
    'Hi, my name is Ankit Sharma. I want admission in the JEE batch for my son. Please call me urgently on 9876543210.',
    'What are your timings and fees for the Class 10 maths coaching?',
    'Hello, this is Neha Verma. I need a spoken English course for my daughter, starting this week. My email is neha.verma@example.com',
    'Do you offer a demo class? I am Rohit, number 98111 22334. No hurry, just checking for next month.',
    'I want to join your NEET batch, please tell me about admission',
  ];
  $('#samples').innerHTML = SAMPLES.map((s, i) =>
    `<button type="button" class="chip" data-i="${i}">${esc(s.slice(0, 70))}…</button>`).join('');
  $('#samples').addEventListener('click', (e) => {
    const b = e.target.closest('.chip');
    if (b) $('#enquiryForm').message.value = SAMPLES[+b.dataset.i];
  });

  function renderResult(r) {
    const x = r.extracted, lead = r.lead;
    const leadHtml = lead
      ? `<dl class="kv">
           <dt>Lead</dt><dd>#${lead.id} ${r.lead_created ? '(new)' : '(existing lead updated)'}</dd>
           <dt>Name</dt><dd>${esc(lead.name || '—')}</dd>
           <dt>Contact</dt><dd>${esc(lead.contact || 'Not provided')}</dd>
           <dt>Requirement</dt><dd>${esc(lead.requirement)}</dd>
           <dt>Urgency</dt><dd>${pill(lead.urgency)}</dd>
         </dl>`
      : '<p class="muted">No buying intent or contact details detected, so this was treated as a general question (no lead created).</p>';
    const remHtml = r.reminders.length
      ? `<ul class="list">${r.reminders.map((m) =>
        `<li><div>${esc(m.title)}</div><small>${fmt(m.due_at)}</small></li>`).join('')}</ul>`
      : '<p class="muted">No new reminders created.</p>';
    $('#result').innerHTML =
      `<h4>Suggested reply ${pill(r.ai_mode === 'ai' ? 'done' : 'pending')} <small class="muted">${r.ai_mode === 'ai' ? 'AI-generated' : 'mock engine'} · extraction: ${esc(x.method)}</small></h4>` +
      `<div class="reply-box">${esc(r.reply)}</div>` +
      `<h4>Extracted lead</h4>${leadHtml}<h4>Workflow reminders</h4>${remHtml}`;
  }

  $('#enquiryForm').addEventListener('submit', async (e) => {
    e.preventDefault();
    const f = e.target, btn = $('button[type=submit]', f);
    btn.disabled = true; btn.textContent = 'Processing…';
    try {
      const r = await api('/enquiries', {
        method: 'POST',
        body: { customer_name: f.customer_name.value.trim(), channel: f.channel.value, message: f.message.value.trim() },
      });
      renderResult(r);
      toast('Enquiry processed');
    } catch (err) { toast(err.message, true); }
    finally { btn.disabled = false; btn.textContent = 'Process enquiry'; }
  });

  // ---------- leads ----------
  async function loadLeads() {
    const p = new URLSearchParams();
    const q = $('#leadQ').value.trim(), st = $('#leadStatus').value, ur = $('#leadUrgency').value;
    if (q) p.set('q', q);
    if (st) p.set('status', st);
    if (ur) p.set('urgency', ur);
    const rows = await api('/leads?' + p.toString());
    loadLeads.rows = rows;
    $('#leadsBody').innerHTML = rows.length ? rows.map((l) =>
      `<tr>
        <td>${l.id}</td><td>${esc(l.name || '—')}</td><td>${esc(l.contact || '—')}</td>
        <td style="max-width:300px">${esc(l.requirement)}</td>
        <td><select data-id="${l.id}" data-field="urgency">${opts(URGENCIES, l.urgency)}</select></td>
        <td><select data-id="${l.id}" data-field="status">${opts(STATUSES, l.status)}</select></td>
        <td>${l.pending_reminders}</td><td>${fmt(l.created_at)}</td>
        <td style="white-space:nowrap">
          <button class="btn sm" data-act="edit" data-id="${l.id}">Edit</button>
          <button class="btn sm danger" data-act="delete" data-id="${l.id}">Delete</button>
        </td></tr>`).join('')
      : '<tr><td colspan="9" class="muted center">No leads match your filters.</td></tr>';
  }

  let leadTimer;
  $('#leadQ').addEventListener('input', () => { clearTimeout(leadTimer); leadTimer = setTimeout(() => loadLeads().catch((e) => toast(e.message, true)), 250); });
  ['#leadStatus', '#leadUrgency'].forEach((s) => $(s).addEventListener('change', () => loadLeads().catch((e) => toast(e.message, true))));
  $('#leadReset').addEventListener('click', () => { $('#leadQ').value = ''; $('#leadStatus').value = ''; $('#leadUrgency').value = ''; loadLeads().catch((e) => toast(e.message, true)); });

  $('#leadsBody').addEventListener('change', async (e) => {
    const el = e.target.closest('select[data-field]');
    if (!el) return;
    try {
      await api(`/leads/${el.dataset.id}`, { method: 'PATCH', body: { [el.dataset.field]: el.value } });
      toast(`Lead #${el.dataset.id} ${el.dataset.field} → ${el.value}`);
      await loadLeads();
    } catch (err) { toast(err.message, true); await loadLeads(); }
  });
  $('#leadsBody').addEventListener('click', async (e) => {
    const b = e.target.closest('button[data-act]');
    if (!b) return;
    const id = +b.dataset.id;
    if (b.dataset.act === 'edit') {
      openLeadDialog(loadLeads.rows.find((l) => l.id === id));
    } else if (confirm(`Delete lead #${id} and its reminders?`)) {
      try { await api(`/leads/${id}`, { method: 'DELETE' }); toast('Lead deleted'); await loadLeads(); }
      catch (err) { toast(err.message, true); }
    }
  });

  const dlg = $('#leadDialog');
  let editingLeadId = null;
  function openLeadDialog(lead) {
    editingLeadId = lead ? lead.id : null;
    $('#leadDialogTitle').textContent = lead ? `Edit lead #${lead.id}` : 'New lead';
    $('#ldName').value = lead?.name || '';
    $('#ldContact').value = lead?.contact || '';
    $('#ldReq').value = lead?.requirement || '';
    $('#ldUrgency').value = lead?.urgency || 'low';
    $('#ldStatus').value = lead?.status || 'new';
    $('#ldNotes').value = lead?.notes || '';
    dlg.showModal();
  }
  $('#leadNew').addEventListener('click', () => openLeadDialog(null));
  $('#ldCancel').addEventListener('click', () => dlg.close());
  $('#ldSave').addEventListener('click', async () => {
    const body = {
      name: $('#ldName').value.trim(), contact: $('#ldContact').value.trim(),
      requirement: $('#ldReq').value.trim(), urgency: $('#ldUrgency').value,
      status: $('#ldStatus').value, notes: $('#ldNotes').value.trim(),
    };
    if (!body.requirement) { toast('Requirement is required', true); return; }
    try {
      if (editingLeadId) await api(`/leads/${editingLeadId}`, { method: 'PATCH', body });
      else await api('/leads', { method: 'POST', body });
      dlg.close();
      toast(editingLeadId ? 'Lead updated' : 'Lead created with follow-up reminder');
      await loadLeads();
    } catch (err) { toast(err.message, true); }
  });

  // ---------- reminders ----------
  async function loadReminders() {
    const st = $('#remStatus').value;
    const [rows, leads] = await Promise.all([api('/reminders' + (st ? `?status=${st}` : '')), api('/leads')]);
    $('#remLead').innerHTML = '<option value="">— General task —</option>' +
      leads.map((l) => `<option value="${l.id}">#${l.id} ${esc(l.name || l.contact || 'Unnamed')}</option>`).join('');
    if (!$('#remForm').due.value) $('#remForm').due.value = toLocalInput(new Date(Date.now() + 3600e3));
    $('#remBody').innerHTML = rows.length ? rows.map((r) =>
      `<tr class="${r.is_overdue ? 'overdue' : ''}">
        <td style="white-space:nowrap">${fmt(r.due_at)}${r.is_overdue ? '<br>' + pill('overdue') : ''}</td>
        <td>${esc(r.title)}${r.notes ? `<br><small class="muted">${esc(r.notes)}</small>` : ''}</td>
        <td>${esc(r.lead_name || r.lead_contact || '—')}</td><td>${pill(r.status)}</td>
        <td style="white-space:nowrap">
          ${r.status === 'pending'
            ? `<button class="btn sm" data-act="done" data-id="${r.id}">✓ Done</button>
               <button class="btn sm" data-act="dismissed" data-id="${r.id}">Dismiss</button>`
            : `<button class="btn sm" data-act="pending" data-id="${r.id}">Reopen</button>`}
          <button class="btn sm danger" data-act="delete" data-id="${r.id}">✕</button>
        </td></tr>`).join('')
      : '<tr><td colspan="5" class="muted center">No reminders found.</td></tr>';
  }
  $('#remStatus').addEventListener('change', () => loadReminders().catch((e) => toast(e.message, true)));
  $('#remBody').addEventListener('click', async (e) => {
    const b = e.target.closest('button[data-act]');
    if (!b) return;
    try {
      if (b.dataset.act === 'delete') await api(`/reminders/${b.dataset.id}`, { method: 'DELETE' });
      else await api(`/reminders/${b.dataset.id}`, { method: 'PATCH', body: { status: b.dataset.act } });
      await loadReminders();
    } catch (err) { toast(err.message, true); }
  });
  $('#remForm').addEventListener('submit', async (e) => {
    e.preventDefault();
    const f = e.target;
    try {
      await api('/reminders', {
        method: 'POST',
        body: {
          lead_id: f.lead_id.value ? +f.lead_id.value : null,
          title: f.title.value.trim(),
          notes: f.notes.value.trim(),
          due_at: new Date(f.due.value).toISOString(),
        },
      });
      f.title.value = ''; f.notes.value = ''; f.due.value = '';
      toast('Reminder added');
      await loadReminders();
    } catch (err) { toast(err.message, true); }
  });

  // ---------- business & FAQs ----------
  async function loadBusiness() {
    const [biz, faqs] = await Promise.all([api('/business'), api('/faqs')]);
    const f = $('#bizForm');
    ['name', 'business_type', 'description', 'phone', 'email', 'address', 'working_hours', 'services', 'tone']
      .forEach((k) => { f[k].value = biz[k] || ''; });
    renderFaqs(faqs);
  }
  function renderFaqs(faqs) {
    renderFaqs.data = faqs;
    $('#faqList').innerHTML = faqs.length ? faqs.map((q) =>
      `<div class="faq"><b>${esc(q.question)}</b>${esc(q.answer)}
        ${q.keywords ? `<div class="muted">Keywords: ${esc(q.keywords)}</div>` : ''}
        <div class="row"><button class="btn sm" data-act="edit" data-id="${q.id}">Edit</button>
        <button class="btn sm danger" data-act="delete" data-id="${q.id}">Delete</button></div></div>`).join('')
      : '<p class="muted">No FAQs yet. Add some so the assistant can answer accurately.</p>';
  }
  $('#bizForm').addEventListener('submit', async (e) => {
    e.preventDefault();
    const f = e.target, body = {};
    ['name', 'business_type', 'description', 'phone', 'email', 'address', 'working_hours', 'services', 'tone']
      .forEach((k) => { body[k] = f[k].value.trim(); });
    try { await api('/business', { method: 'PUT', body }); toast('Business profile saved'); await refreshHeader(); }
    catch (err) { toast(err.message, true); }
  });

  const faqForm = $('#faqForm');
  function resetFaqForm() {
    faqForm.reset(); faqForm.id.value = '';
    $('#faqSave').textContent = 'Add FAQ'; $('#faqCancel').hidden = true;
  }
  $('#faqCancel').addEventListener('click', resetFaqForm);
  faqForm.addEventListener('submit', async (e) => {
    e.preventDefault();
    const body = { question: faqForm.question.value.trim(), answer: faqForm.answer.value.trim(), keywords: faqForm.keywords.value.trim() };
    const id = faqForm.id.value;
    try {
      await api(id ? `/faqs/${id}` : '/faqs', { method: id ? 'PUT' : 'POST', body });
      toast(id ? 'FAQ updated' : 'FAQ added');
      resetFaqForm();
      renderFaqs(await api('/faqs'));
    } catch (err) { toast(err.message, true); }
  });
  $('#faqList').addEventListener('click', async (e) => {
    const b = e.target.closest('button[data-act]');
    if (!b) return;
    const id = +b.dataset.id;
    if (b.dataset.act === 'edit') {
      const q = renderFaqs.data.find((x) => x.id === id);
      faqForm.id.value = q.id; faqForm.question.value = q.question;
      faqForm.answer.value = q.answer; faqForm.keywords.value = q.keywords;
      $('#faqSave').textContent = 'Update FAQ'; $('#faqCancel').hidden = false;
      faqForm.scrollIntoView({ behavior: 'smooth', block: 'center' });
    } else if (confirm('Delete this FAQ?')) {
      try { await api(`/faqs/${id}`, { method: 'DELETE' }); toast('FAQ deleted'); renderFaqs(await api('/faqs')); }
      catch (err) { toast(err.message, true); }
    }
  });

  // ---------- init ----------
  refreshHeader();
  showTab(location.hash.replace('#', '') || 'dashboard');
})();