// Served only on the private dashboard. Messages and replies stay in this tab.
(() => {
  'use strict';
  const ring = document.getElementById('ring');
  if (!ring) return;
  function add(parent, tag, cls, text) {
    const el = document.createElement(tag);
    if (cls) el.className = cls;
    if (text) el.textContent = text;
    parent.appendChild(el);
    return el;
  }
  const panel = add(ring.parentNode, 'details', 'panel bw-chat');
  ring.before(panel);
  const summary = add(panel, 'summary');
  add(summary, 'span', 'bw-mark', '✳').setAttribute('aria-hidden', 'true');
  add(summary, 'strong', '', 'Ask beast-watch');
  add(summary, 'span', 'bw-hint', 'Local model · Read only');
  const main = add(panel, 'div', 'bw-main');
  add(main, 'p', 'bw-intro', 'Each question uses a fresh snapshot and one available inference stream. Check important answers against the charts.');
  const log = add(main, 'div', 'bw-log');
  log.tabIndex = 0;
  log.setAttribute('aria-label', 'Questions and answers');
  log.setAttribute('role', 'region');
  const presets = add(main, 'div', 'bw-presets');
  const form = add(main, 'form', 'bw-form');
  const input = add(form, 'textarea');
  input.rows = 2;
  input.maxLength = 1200;
  input.placeholder = 'Ask about load, memory, links or alerts…';
  input.setAttribute('aria-label', 'System question');
  input.autocomplete = 'off';
  const send = add(form, 'button', 'bw-send', 'Ask ↑');
  send.type = 'submit';
  const foot = add(main, 'div', 'bw-foot');
  const status = add(foot, 'span', '', 'History clears on reload.');
  status.setAttribute('role', 'status');
  const clear = add(foot, 'button', '', 'Clear chat');
  let history = [], active;
  clear.onclick = () => {
    if (active) return;
    history = [];
    log.replaceChildren();
    input.value = '';
    presets.hidden = false;
    status.textContent = 'Chat cleared.';
    input.focus();
  };
  for (const [title, question] of [
    ['Check the ring', 'Are all paths healthy? Explain any issues and compare the current traffic.'],
    ['Find bottlenecks', 'What is limiting performance right now? Distinguish measurements from guesses.'],
    ['Compare storage', 'Which machine has the most free storage? Compare the nodes in GiB.']
  ]) {
    add(presets, 'button', '', title).onclick = () => {
      input.value = question;
      input.focus();
    };
  }
  input.onkeydown = e => {
    if (e.key === 'Enter' && !e.shiftKey && !e.isComposing && !active &&
        window.matchMedia('(pointer:fine)').matches) {
      e.preventDefault();
      form.requestSubmit();
    }
  };
  form.onsubmit = async e => {
    e.preventDefault();
    if (active) { active.abort(); return; }
    const question = input.value.trim();
    if (!question) { input.focus(); return; }
    active = new AbortController();
    send.textContent = 'Stop';
    input.readOnly = clear.disabled = presets.hidden = true;
    input.value = '';
    const turn = add(log, 'article', 'bw-turn');
    if (log.children.length > 20) log.firstElementChild.remove();
    add(turn, 'p', 'bw-user', question);
    const meta = add(turn, 'small', 'bw-source', 'Checking for an available stream…');
    const answer = add(turn, 'p', 'bw-reply');
    status.textContent = 'Reading live statistics…';
    log.scrollTop = log.scrollHeight;
    let complete = false, error = 'The reply was interrupted. Try again.';
    try {
      const res = await fetch('/api/watch/ask', {
        method: 'POST', headers: {'Content-Type':'application/json', 'X-Beast-Watch':'1'},
        body: JSON.stringify({question, history}), signal: active.signal, redirect: 'error'
      });
      if (!res.ok) {
        error = (await res.json()).error || error;
        throw new Error();
      }
      const reader = res.body.getReader(), decoder = new TextDecoder();
      let buffer = '';
      while (true) {
        const part = await reader.read();
        if (part.done) break;
        buffer += decoder.decode(part.value, {stream:true});
        const lines = buffer.split('\n');
        buffer = lines.pop();
        for (const line of lines) {
          const item = JSON.parse(line);
          const follow = log.scrollHeight - log.scrollTop - log.clientHeight < 56;
          if (item.sampled) {
            meta.textContent = item.model + ' · Snapshot ' + new Date(item.sampled * 1000).toLocaleTimeString();
            status.textContent = 'Answering…';
          }
          if (item.text) answer.append(document.createTextNode(item.text));
          if (item.done) complete = true;
          if (follow) log.scrollTop = log.scrollHeight;
        }
      }
      if (!complete || !answer.textContent.trim()) throw new Error();
      history.push([question, Array.from(answer.textContent).slice(0, 1700).join('')]);
      history = history.slice(-3);
      // Keep even heavily escaped text within the server's request limit.
      while (history.length && JSON.stringify(history).length > 5000) history.shift();
      status.textContent = 'Answered · Up to three prior turns used for follow-ups.';
    } catch (_) {
      if (active.signal.aborted) error = 'Stopped.';
      if (!answer.textContent) turn.remove();
      else add(turn, 'small', 'bw-source', 'Incomplete reply');
      input.value = question;
      status.textContent = error;
    } finally {
      active = null;
      input.readOnly = clear.disabled = false;
      send.textContent = 'Ask ↑';
      presets.hidden = log.children.length > 0;
    }
  };
})();
