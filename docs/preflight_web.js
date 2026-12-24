/* Browser-safe preflight checks for docs/demo.html (also require()-able in Node). */
(function (root) {
  function lineOf(text, index) {
    return text.slice(0, index).split('\n').length;
  }

  function checkPython(text) {
    const stack = [];
    const pairs = { ')': '(', ']': '[', '}': '{' };
    let quote = null;
    for (let i = 0; i < text.length; i++) {
      const ch = text[i];
      if (quote) {
        if (ch === '\\') { i++; continue; }
        if (ch === quote) quote = null;
        continue;
      }
      if (ch === '"' || ch === "'") { quote = ch; continue; }
      if (ch === '#') {
        while (i < text.length && text[i] !== '\n') i++;
        continue;
      }
      if (ch === '(' || ch === '[' || ch === '{') stack.push({ ch, line: lineOf(text, i) });
      else if (pairs[ch]) {
        const top = stack.pop();
        if (!top || top.ch !== pairs[ch]) {
          return 'syntax error at line ' + lineOf(text, i) + ': unexpected ' + ch;
        }
      }
    }
    if (quote) return 'syntax error: unterminated string literal';
    if (stack.length) return 'syntax error at line ' + stack[stack.length - 1].line + ': unclosed ' + stack[stack.length - 1].ch;
    return null;
  }

  function checkContent(filename, text, maxBytes) {
    const errors = [];
    const bytes = new TextEncoder().encode(text).length;
    if (maxBytes && bytes > maxBytes) {
      errors.push('error: ' + filename + ': ' + bytes + ' bytes exceeds limit ' + maxBytes);
    }
    const ext = (filename.split('.').pop() || '').toLowerCase();
    if (ext === 'json') {
      try {
        JSON.parse(text);
      } catch (e) {
        const m = /position (\d+)/.exec(e.message);
        const line = m ? lineOf(text, Number(m[1])) : 1;
        errors.push('error: ' + filename + ': invalid JSON at line ' + line + ': ' + e.message);
      }
    } else if (ext === 'py') {
      const problem = checkPython(text);
      if (problem) errors.push('error: ' + filename + ': ' + problem);
    }
    return { ok: errors.length === 0, checked: 1, bytes, errors };
  }

  root.checkContent = checkContent;
  root.checkPython = checkPython;
  if (typeof module !== 'undefined' && module.exports) {
    module.exports = { checkContent, checkPython };
  }
})(typeof globalThis !== 'undefined' ? globalThis : this);
