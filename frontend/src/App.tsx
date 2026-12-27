import { useCallback, useEffect, useMemo, useRef, useState } from 'react';

const API = (import.meta as any).env?.VITE_API_URL || 'http://localhost:8000';
type CellType = 'code' | 'markdown' | 'raw';
type Output = { kind: string; data: any };
type Cell = { id: string; type: CellType; source: string; outputs: Output[]; execution_count: number | null; duration_ms?: number; status?: string; collapsed?: boolean; outputCollapsed?: boolean };
type Notebook = { id: string; title: string; cells: Cell[]; favorite?: boolean; trashed?: boolean };
const uid = () => Math.random().toString(36).slice(2) + Date.now().toString(36);
const newCell = (type: CellType = 'code', source = ''): Cell => ({ id: uid(), type, source, outputs: [], execution_count: null });

function md(text: string) {
  return text.split('\n').map((line, i) => {
    const bold = line.replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>').replace(/`(.+?)`/g, '<code>$1</code>');
    if (line.startsWith('# ')) return <h1 key={i} dangerouslySetInnerHTML={{ __html: bold.slice(2) }} />;
    if (line.startsWith('## ')) return <h2 key={i} dangerouslySetInnerHTML={{ __html: bold.slice(3) }} />;
    if (line.startsWith('- ')) return <li key={i} dangerouslySetInnerHTML={{ __html: bold.slice(2) }} />;
    return <p key={i} dangerouslySetInnerHTML={{ __html: bold || '&nbsp;' }} />;
  });
}

function OutputView({ output }: { output: Output }) {
  if (output.kind === 'image') return <img className="output-img" src={output.data} alt="cell output" />;
  if (output.kind === 'svg') return <div dangerouslySetInnerHTML={{ __html: output.data }} />;
  if (output.kind === 'html') return <div className="rich" dangerouslySetInnerHTML={{ __html: output.data }} />;
  if (output.kind === 'json') return <pre>{JSON.stringify(output.data, null, 2)}</pre>;
  if (output.kind === 'table' && Array.isArray(output.data) && output.data.length) {
    const cols = Object.keys(output.data[0]);
    return <table><thead><tr>{cols.map(c => <th key={c}>{c}</th>)}</tr></thead>
      <tbody>{output.data.map((row: any, i: number) => <tr key={i}>{cols.map(c => <td key={c}>{String(row[c])}</td>)}</tr>)}</tbody></table>;
  }
  return <pre className={output.kind === 'error' ? 'error' : ''}>{String(output.data)}</pre>;
}

export default function App() {
  const [token, setToken] = useState(localStorage.getItem('neuron-token') || '');
  const [email, setEmail] = useState('demo@neuron.ai');
  const [password, setPassword] = useState('demo1234');
  const [notebooks, setNotebooks] = useState<Notebook[]>([]);
  const [openIds, setOpenIds] = useState<string[]>([]);
  const [activeId, setActiveId] = useState('');
  const [theme, setTheme] = useState<'dark' | 'light'>((localStorage.getItem('neuron-theme') as any) || 'dark');
  const [fontSize, setFontSize] = useState(14);
  const [search, setSearch] = useState('');
  const [message, setMessage] = useState('');
  const [files, setFiles] = useState<any[]>([]);
  const [preview, setPreview] = useState<any>(null);
  const [dataset, setDataset] = useState<any>(null);
  const [ml, setMl] = useState<any>(null);
  const [variables, setVariables] = useState<any[]>([]);
  const [terminalOut, setTerminalOut] = useState('Restricted terminal. Try: ls, pwd, python --version, pip list');
  const [terminalCmd, setTerminalCmd] = useState('');
  const [aiPrompt, setAiPrompt] = useState('generate fibonacci code');
  const [aiResult, setAiResult] = useState<any>(null);
  const [comments, setComments] = useState<any[]>([]);
  const [commentText, setCommentText] = useState('');
  const [presence, setPresence] = useState(0);
  const [versions, setVersions] = useState<any[]>([]);
  const [packages, setPackages] = useState<any>(null);
  const [history, setHistory] = useState<string[]>([]);
  const [future, setFuture] = useState<string[]>([]);
  const [clipboard, setClipboard] = useState<Cell | null>(null);
  const [panel, setPanel] = useState<'ai' | 'vars' | 'data' | 'comments'>('ai');
  const wsRef = useRef<WebSocket | null>(null);
  const active = notebooks.find(n => n.id === activeId);
  const sessionId = activeId || 'default';

  const api = useCallback(async (path: string, options: RequestInit = {}) => {
    const res = await fetch(API + path, {
      ...options,
      headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}`, ...(options.headers || {}) },
    });
    if (!res.ok) throw new Error((await res.json().catch(() => ({}))).detail || res.statusText);
    return res.json();
  }, [token]);

  const load = useCallback(async () => {
    if (!token) return;
    const list = await api('/api/notebooks');
    setNotebooks(list);
    const visible = list.filter((n: Notebook) => !n.trashed);
    if (visible.length && !activeId) { setActiveId(visible[0].id); setOpenIds([visible[0].id]); }
    setFiles(await api('/api/files').catch(() => []));
  }, [api, token, activeId]);

  useEffect(() => { load().catch(e => setMessage(e.message)); }, [token]); // eslint-disable-line
  useEffect(() => { document.documentElement.dataset.theme = theme; localStorage.setItem('neuron-theme', theme); }, [theme]);

  useEffect(() => {
    if (!activeId || !token) return;
    api(`/api/notebooks/${activeId}/comments`).then(setComments).catch(() => {});
    api(`/api/notebooks/${activeId}/versions`).then(setVersions).catch(() => {});
    const ws = new WebSocket(API.replace('http', 'ws') + `/ws/notebooks/${activeId}?name=Vinay`);
    wsRef.current = ws;
    ws.onmessage = event => {
      const data = JSON.parse(event.data);
      if (data.type === 'presence') setPresence(data.users);
      if (data.type === 'comment') setComments(prev => [...prev, data.comment]);
    };
    return () => ws.close();
  }, [activeId, token]); // eslint-disable-line

  const updateActive = (cells: Cell[], title = active?.title) => {
    if (!active) return;
    setHistory(h => [...h.slice(-30), JSON.stringify(active.cells)]);
    setFuture([]);
    setNotebooks(list => list.map(n => n.id === active.id ? { ...n, cells, title: title || n.title } : n));
  };

  const save = async (nb = active) => {
    if (!nb) return;
    await api(`/api/notebooks/${nb.id}`, { method: 'PUT', body: JSON.stringify({ title: nb.title, cells: nb.cells }) });
    localStorage.setItem('neuron-autosave-' + nb.id, JSON.stringify(nb));
    setMessage('Saved ✓');
  };

  useEffect(() => {
    if (!active) return;
    const timer = setTimeout(() => save(active).catch(() => {}), 2500);
    return () => clearTimeout(timer);
  }, [active?.cells]); // eslint-disable-line

  const login = async (register = false) => {
    try {
      const res = await fetch(API + (register ? '/api/auth/register' : '/api/auth/login'), {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ name: 'Vinay', email, password }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Login failed');
      localStorage.setItem('neuron-token', data.token);
      setToken(data.token);
    } catch (e: any) { setMessage(e.message + ' — is the backend running on ' + API + '?'); }
  };

  const createNotebook = async () => {
    const nb = await api('/api/notebooks', { method: 'POST', body: JSON.stringify({ title: 'Untitled Notebook', cells: [newCell()] }) });
    setNotebooks(list => [nb, ...list]); setOpenIds(ids => [...new Set([...ids, nb.id])]); setActiveId(nb.id);
  };

  const runCell = async (cell: Cell, insertAfter = false) => {
    if (!active || cell.type !== 'code') return;
    updateActive(active.cells.map(c => c.id === cell.id ? { ...c, status: 'running' } : c));
    try {
      const result = await api('/api/kernel/execute', { method: 'POST', body: JSON.stringify({ session_id: sessionId, code: cell.source }) });
      const outputs: Output[] = [];
      if (result.stdout) outputs.push({ kind: 'text', data: result.stdout });
      if (result.stderr) outputs.push({ kind: 'error', data: result.stderr });
      outputs.push(...(result.outputs || []));
      if (result.result) outputs.push({ kind: 'text', data: result.result });
      if (result.error) outputs.push({ kind: 'error', data: result.error });
      setNotebooks(list => list.map(n => {
        if (n.id !== active.id) return n;
        let cells = n.cells.map(c => c.id === cell.id
          ? { ...c, outputs, execution_count: result.execution_count, duration_ms: result.duration_ms, status: result.status } : c);
        if (insertAfter) {
          const idx = cells.findIndex(c => c.id === cell.id);
          cells = [...cells.slice(0, idx + 1), newCell(), ...cells.slice(idx + 1)];
        }
        return { ...n, cells };
      }));
      refreshVars();
    } catch (e: any) { setMessage(e.message); }
  };

  const runMany = async (cells: Cell[]) => { for (const cell of cells) await runCell(cell); };
  const refreshVars = async () => {
    const data = await api(`/api/kernel/${sessionId}/variables`).catch(() => ({ variables: [] }));
    setVariables(data.variables);
  };

  const exportAs = async (format: string) => {
    if (!active) return;
    await save();
    const res = await fetch(`${API}/api/notebooks/${active.id}/export?format=${format}`, { headers: { Authorization: `Bearer ${token}` } });
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a'); a.href = url; a.download = `${active.title}.${format}`; a.click();
    URL.revokeObjectURL(url);
  };

  const upload = async (file: File, ipynb = false) => {
    const form = new FormData(); form.append('file', file);
    const res = await fetch(API + (ipynb ? '/api/ipynb/import' : '/api/files/upload'), {
      method: 'POST', headers: { Authorization: `Bearer ${token}` }, body: form,
    });
    const data = await res.json();
    if (!res.ok) { setMessage(data.detail || 'Upload failed'); return; }
    if (ipynb) { setNotebooks(list => [data, ...list]); setOpenIds(ids => [...ids, data.id]); setActiveId(data.id); }
    else setFiles(await api('/api/files'));
    setMessage('Uploaded ✓');
  };

  const analyzeCsv = async (text: string) => {
    const data = await api('/api/dataset/analyze', { method: 'POST', body: JSON.stringify({ command: text }) });
    setDataset({ ...data, csv: text }); setPanel('data');
  };

  const askAI = async (action: string) => {
    const selected = active?.cells.find(c => c.type === 'code')?.source || '';
    const data = await api('/api/ai/assist', { method: 'POST', body: JSON.stringify({ action, prompt: aiPrompt, code: selected }) });
    setAiResult(data);
  };

  const visibleNotebooks = useMemo(() => notebooks.filter(n =>
    n.title.toLowerCase().includes(search.toLowerCase())), [notebooks, search]);

  if (!token) return (
    <main className="login">
      <section className="login-card">
        <div className="logo">🧠</div>
        <h1>NEURON NOTEBOOK</h1>
        <p>Code. Compute. Visualize. Collaborate.</p>
        <p className="byline">👑 Built by Vinay 👑</p>
        <input value={email} onChange={e => setEmail(e.target.value)} placeholder="Email" />
        <input type="password" value={password} onChange={e => setPassword(e.target.value)} placeholder="Password" />
        <button className="primary" onClick={() => login()}>Login</button>
        <button onClick={() => login(true)}>Register</button>
        <small>Demo: demo@neuron.ai / demo1234</small>
        {message && <p className="error">{message}</p>}
      </section>
    </main>
  );

  return (
    <div className="shell">
      <header>
        <div className="brand">🧠 <strong>NEURON NOTEBOOK</strong> <span>by Vinay</span></div>
        <nav>
          <button onClick={createNotebook}>＋ Notebook</button>
          <button onClick={() => save()}>💾 Save</button>
          <button onClick={() => active && runMany(active.cells)}>▶▶ Run All</button>
          <button onClick={async () => { await api(`/api/kernel/${sessionId}/restart`, { method: 'POST' }); setMessage('Kernel restarted'); }}>↻ Kernel</button>
          <button onClick={async () => { await api(`/api/kernel/${sessionId}/interrupt`, { method: 'POST' }); setMessage('Interrupt sent'); }}>■ Interrupt</button>
          <button onClick={() => active && updateActive(active.cells.map(c => ({ ...c, outputs: [], execution_count: null })))}>Clear Outputs</button>
          <select onChange={e => e.target.value && exportAs(e.target.value)} defaultValue="">
            <option value="">Export…</option><option value="ipynb">.ipynb</option><option value="py">.py</option>
            <option value="md">Markdown</option><option value="html">HTML</option>
          </select>
          <button onClick={() => setTheme(theme === 'dark' ? 'light' : 'dark')}>{theme === 'dark' ? '☀ Light' : '🌙 Dark'}</button>
          <label>Font <input type="range" min="11" max="20" value={fontSize} onChange={e => setFontSize(+e.target.value)} /></label>
          <span title="Collaboration presence">👥 {presence}</span>
          <button onClick={() => { localStorage.removeItem('neuron-token'); setToken(''); }}>Logout</button>
        </nav>
      </header>
      {message && <div className="toast" onClick={() => setMessage('')}>{message}</div>}
      <div className="layout">
        <aside className="left">
          <input placeholder="🔎 Search notebooks/files" value={search} onChange={e => setSearch(e.target.value)} />
          <h3>Notebooks</h3>
          {visibleNotebooks.map(nb => (
            <div key={nb.id} className={'file-row ' + (nb.id === activeId ? 'active' : '')}>
              <button className="grow" onClick={() => { setActiveId(nb.id); setOpenIds(ids => [...new Set([...ids, nb.id])]); }}>
                {nb.trashed ? '🗑' : nb.favorite ? '⭐' : '📓'} {nb.title}
              </button>
              <button title="Favorite" onClick={async () => { const u = await api(`/api/notebooks/${nb.id}/favorite`, { method: 'POST' }); setNotebooks(l => l.map(n => n.id === nb.id ? u : n)); }}>⭐</button>
              <button title="Duplicate" onClick={async () => { const u = await api(`/api/notebooks/${nb.id}/duplicate`, { method: 'POST' }); setNotebooks(l => [u, ...l]); }}>⧉</button>
              {nb.trashed
                ? <button title="Restore" onClick={async () => { await api(`/api/notebooks/${nb.id}/restore`, { method: 'POST' }); load(); }}>↩</button>
                : <button title="Trash" onClick={async () => { await api(`/api/notebooks/${nb.id}`, { method: 'DELETE' }); load(); }}>🗑</button>}
            </div>
          ))}
          <h3>Files & datasets</h3>
          <label className="upload">⬆ Upload file<input type="file" hidden onChange={e => e.target.files?.[0] && upload(e.target.files[0])} /></label>
          <label className="upload">⬆ Import .ipynb<input type="file" accept=".ipynb" hidden onChange={e => e.target.files?.[0] && upload(e.target.files[0], true)} /></label>
          {files.filter(f => f.name.toLowerCase().includes(search.toLowerCase())).map(f => (
            <div key={f.name} className="file-row">
              <button className="grow" onClick={async () => setPreview(await api(`/api/files/${encodeURIComponent(f.name)}/preview`))}>📄 {f.name}</button>
              {f.name.endsWith('.csv') && <button title="Analyze" onClick={async () => {
                const p = await api(`/api/files/${encodeURIComponent(f.name)}/preview`);
                analyzeCsv(p.rows.map((r: string[]) => r.join(',')).join('\n'));
              }}>📊</button>}
              <button title="Delete" onClick={async () => { await api(`/api/files/${encodeURIComponent(f.name)}`, { method: 'DELETE' }); setFiles(await api('/api/files')); }}>🗑</button>
            </div>
          ))}
          {preview && <div className="preview">{preview.kind === 'image'
            ? <img src={preview.data} alt="preview" />
            : preview.kind === 'csv'
              ? <table><tbody>{preview.rows.slice(0, 12).map((r: string[], i: number) => <tr key={i}>{r.map((c, j) => <td key={j}>{c}</td>)}</tr>)}</tbody></table>
              : <pre>{preview.data}</pre>}</div>}
          <h3>Versions</h3>
          <button onClick={async () => { await save(); await api(`/api/notebooks/${activeId}/versions?label=${encodeURIComponent(new Date().toLocaleString())}`, { method: 'POST' }); setVersions(await api(`/api/notebooks/${activeId}/versions`)); }}>＋ Snapshot</button>
          {versions.map(v => <div key={v.id} className="file-row"><span className="grow">{v.label}</span>
            <button onClick={async () => { const nb = await api(`/api/notebooks/${activeId}/versions/${v.id}/restore`, { method: 'POST' }); setNotebooks(l => l.map(n => n.id === nb.id ? nb : n)); }}>Restore</button></div>)}
          <h3>Packages</h3>
          <button onClick={async () => setPackages(await api('/api/packages'))}>List packages</button>
          {packages && <small>{packages.packages.length} installed · install {packages.install_enabled ? 'enabled' : 'disabled (safe default)'}</small>}
        </aside>

        <main className="center">
          <div className="tabs">
            {openIds.map(id => { const nb = notebooks.find(n => n.id === id); if (!nb) return null; return (
              <button key={id} className={id === activeId ? 'tab active' : 'tab'} onClick={() => setActiveId(id)}>
                {nb.title} <span onClick={e => { e.stopPropagation(); setOpenIds(ids => ids.filter(x => x !== id)); }}>×</span>
              </button>); })}
          </div>
          {active ? <>
            <input className="title" value={active.title} onChange={e => updateActive(active.cells, e.target.value)} />
            <div className="toolbar">
              <button onClick={() => updateActive([...active.cells, newCell('code')])}>＋ Code</button>
              <button onClick={() => updateActive([...active.cells, newCell('markdown', '## Notes')])}>＋ Markdown</button>
              <button onClick={() => updateActive([...active.cells, newCell('raw', 'raw text')])}>＋ Raw</button>
              <button disabled={!clipboard} onClick={() => clipboard && updateActive([...active.cells, { ...clipboard, id: uid() }])}>Paste cell</button>
              <button disabled={!history.length} onClick={() => { const prev = history[history.length - 1]; setFuture(f => [JSON.stringify(active.cells), ...f]); setHistory(h => h.slice(0, -1)); setNotebooks(l => l.map(n => n.id === active.id ? { ...n, cells: JSON.parse(prev) } : n)); }}>Undo</button>
              <button disabled={!future.length} onClick={() => { const next = future[0]; setHistory(h => [...h, JSON.stringify(active.cells)]); setFuture(f => f.slice(1)); setNotebooks(l => l.map(n => n.id === active.id ? { ...n, cells: JSON.parse(next) } : n)); }}>Redo</button>
              <span>Ctrl/Cmd+Enter runs a cell · autosave on</span>
            </div>
            {active.cells.map((cell, index) => (
              <section key={cell.id} className={'cell ' + cell.type} draggable
                onDragStart={e => e.dataTransfer.setData('text/plain', cell.id)}
                onDragOver={e => e.preventDefault()}
                onDrop={e => {
                  const from = active.cells.findIndex(c => c.id === e.dataTransfer.getData('text/plain'));
                  if (from < 0 || from === index) return;
                  const cells = [...active.cells]; const [moved] = cells.splice(from, 1); cells.splice(index, 0, moved); updateActive(cells);
                }}>
                <div className="cell-head">
                  <span>{cell.type === 'code' ? `In [${cell.execution_count ?? ' '}]` : cell.type} · #{index + 1}
                    {cell.status && ` · ${cell.status}`}{cell.duration_ms !== undefined && ` · ${cell.duration_ms}ms`}</span>
                  <span className="spacer" />
                  {cell.type === 'code' && <>
                    <button title="Run" onClick={() => runCell(cell)}>▶</button>
                    <button title="Run + insert" onClick={() => runCell(cell, true)}>▶＋</button>
                    <button title="Run above" onClick={() => runMany(active.cells.slice(0, index + 1))}>↑▶</button>
                    <button title="Run below" onClick={() => runMany(active.cells.slice(index))}>↓▶</button>
                  </>}
                  <select value={cell.type} onChange={e => updateActive(active.cells.map(c => c.id === cell.id ? { ...c, type: e.target.value as CellType } : c))}>
                    <option value="code">Python</option><option value="markdown">Markdown</option><option value="raw">Raw</option>
                  </select>
                  <button title="Move up" onClick={() => { if (!index) return; const cells = [...active.cells]; [cells[index - 1], cells[index]] = [cells[index], cells[index - 1]]; updateActive(cells); }}>↑</button>
                  <button title="Move down" onClick={() => { if (index === active.cells.length - 1) return; const cells = [...active.cells]; [cells[index + 1], cells[index]] = [cells[index], cells[index + 1]]; updateActive(cells); }}>↓</button>
                  <button title="Duplicate" onClick={() => updateActive([...active.cells.slice(0, index + 1), { ...cell, id: uid() }, ...active.cells.slice(index + 1)])}>⧉</button>
                  <button title="Copy" onClick={() => setClipboard(cell)}>Copy</button>
                  <button title="Collapse" onClick={() => updateActive(active.cells.map(c => c.id === cell.id ? { ...c, collapsed: !c.collapsed } : c))}>{cell.collapsed ? 'Expand' : 'Collapse'}</button>
                  <button title="Clear output" onClick={() => updateActive(active.cells.map(c => c.id === cell.id ? { ...c, outputs: [] } : c))}>Clear</button>
                  <button title="Delete" onClick={() => updateActive(active.cells.filter(c => c.id !== cell.id))}>🗑</button>
                </div>
                {!cell.collapsed && <>
                  <div className="editor">
                    <pre className="lines" style={{ fontSize }}>{cell.source.split('\n').map((_, i) => i + 1).join('\n')}</pre>
                    <textarea value={cell.source} spellCheck={false} style={{ fontSize }}
                      onChange={e => setNotebooks(l => l.map(n => n.id === active.id
                        ? { ...n, cells: n.cells.map(c => c.id === cell.id ? { ...c, source: e.target.value } : c) } : n))}
                      onKeyDown={e => {
                        if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') runCell(cell);
                        if (e.key === 'Tab') { e.preventDefault(); const t = e.currentTarget; const v = cell.source.slice(0, t.selectionStart) + '    ' + cell.source.slice(t.selectionEnd);
                          setNotebooks(l => l.map(n => n.id === active.id ? { ...n, cells: n.cells.map(c => c.id === cell.id ? { ...c, source: v } : c) } : n)); }
                      }} />
                  </div>
                  {cell.type === 'markdown' && <div className="markdown">{md(cell.source)}</div>}
                  {!!cell.outputs.length && <div className="outputs">
                    <button className="mini" onClick={() => updateActive(active.cells.map(c => c.id === cell.id ? { ...c, outputCollapsed: !c.outputCollapsed } : c))}>
                      {cell.outputCollapsed ? 'Show output' : 'Hide output'}</button>
                    {!cell.outputCollapsed && cell.outputs.map((o, i) => <OutputView key={i} output={o} />)}
                  </div>}
                </>}
              </section>
            ))}
          </> : <p>Create or open a notebook.</p>}
          <section className="terminal">
            <strong>Terminal</strong><pre>{terminalOut}</pre>
            <form onSubmit={async e => { e.preventDefault();
              try { const r = await api('/api/terminal', { method: 'POST', body: JSON.stringify({ command: terminalCmd }) }); setTerminalOut(r.output || '(no output)'); }
              catch (err: any) { setTerminalOut(err.message); } setTerminalCmd(''); }}>
              <span>$</span><input value={terminalCmd} onChange={e => setTerminalCmd(e.target.value)} placeholder="ls" />
            </form>
          </section>
        </main>

        <aside className="right">
          <div className="panel-tabs">
            {(['ai', 'vars', 'data', 'comments'] as const).map(p =>
              <button key={p} className={panel === p ? 'active' : ''} onClick={() => { setPanel(p); if (p === 'vars') refreshVars(); }}>{p}</button>)}
          </div>
          {panel === 'ai' && <div>
            <h3>🤖 AI Assistant</h3>
            <textarea value={aiPrompt} onChange={e => setAiPrompt(e.target.value)} />
            <div className="wrap">
              {['generate', 'explain', 'debug', 'document', 'test', 'chat'].map(a =>
                <button key={a} onClick={() => askAI(a)}>{a}</button>)}
            </div>
            {aiResult && <div className="ai-result">
              <small>Provider: {aiResult.provider}{aiResult.note ? ` — ${aiResult.note}` : ''}</small>
              <pre>{aiResult.suggestion}</pre>
              <button className="primary" onClick={() => active && updateActive([...active.cells, newCell('code', aiResult.suggestion)])}>
                Apply as new cell</button>
            </div>}
          </div>}
          {panel === 'vars' && <div>
            <h3>Variable Explorer</h3><button onClick={refreshVars}>Refresh</button>
            {variables.map(v => <div key={v.name} className="var"><strong>{v.name}</strong> <em>{v.type}{v.shape ? ` ${JSON.stringify(v.shape)}` : ''}</em><pre>{v.value}</pre></div>)}
            {!variables.length && <p>Run a cell, then refresh.</p>}
          </div>}
          {panel === 'data' && <div>
            <h3>📊 Data Science / ML Lab</h3>
            <textarea id="csv-input" placeholder={'name,marks\nVinay,95\nAsha,88'} />
            <button onClick={() => analyzeCsv((document.getElementById('csv-input') as HTMLTextAreaElement).value)}>Analyze CSV</button>
            {dataset && <div>
              <p>{dataset.rows} rows · {dataset.columns.length} columns · {dataset.duplicates} duplicates</p>
              {Object.entries(dataset.stats).map(([col, s]: any) => <div key={col} className="var">
                <strong>{col}</strong> {s.type} · missing {s.missing} · unique {s.unique}
                {s.mean !== null && <> · mean {s.mean.toFixed(2)} · min {s.min} · max {s.max}</>}
                {s.mean !== null && <svg width="220" height="34"><rect x="0" y="8" width={Math.min(210, Math.abs(s.mean))} height="16" fill="#7c5cff" /></svg>}
              </div>)}
              <h4>ML Lab — linear regression</h4>
              <select id="ml-feature">{dataset.columns.map((c: string) => <option key={c}>{c}</option>)}</select>
              <select id="ml-target">{dataset.columns.map((c: string) => <option key={c}>{c}</option>)}</select>
              <button onClick={async () => setMl(await api('/api/ml/train', { method: 'POST', body: JSON.stringify({
                csv: dataset.csv,
                feature: (document.getElementById('ml-feature') as HTMLSelectElement).value,
                target: (document.getElementById('ml-target') as HTMLSelectElement).value,
              }) }).catch((e: any) => ({ error: e.message })))}>Train</button>
              {ml && <pre>{JSON.stringify(ml, null, 2)}</pre>}
            </div>}
          </div>}
          {panel === 'comments' && <div>
            <h3>💬 Comments · 👥 {presence} online</h3>
            {comments.map(c => <div key={c.id} className="var"><strong>{c.author}</strong><p>{c.text}</p></div>)}
            <input value={commentText} onChange={e => setCommentText(e.target.value)} placeholder="Add a comment" />
            <button className="primary" onClick={async () => {
              const comment = await api(`/api/notebooks/${activeId}/comments`, { method: 'POST', body: JSON.stringify({ cell_id: '', text: commentText }) });
              setComments(c => [...c, comment]); setCommentText('');
              wsRef.current?.send(JSON.stringify({ type: 'comment', comment }));
            }}>Comment</button>
          </div>}
        </aside>
      </div>
      <footer>NEURON NOTEBOOK · Code. Compute. Visualize. Collaborate. · 👑 Built by Vinay 👑</footer>
    </div>
  );
}
