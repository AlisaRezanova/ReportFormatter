import { useEffect, useState } from 'react'
import { createMcpToken, getMcpTokens, revokeMcpToken } from '../api.js'

export default function McpConnections() {
  const [tokens, setTokens] = useState([])
  const [name, setName] = useState('OpenCode')
  const [created, setCreated] = useState(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [copied, setCopied] = useState(null)
  useEffect(() => {
    let active = true
    getMcpTokens().then((data) => { if (active) setTokens(data) }).catch((err) => { if (active) setError(err.message) })
    return () => { active = false }
  }, [])
  const config = JSON.stringify({
    $schema: 'https://opencode.ai/config.json',
    mcp: { servers: { reportformatter: {
      type: 'remote', url: `${window.location.origin}/mcp`, oauth: false,
      headers: { Authorization: 'Bearer {env:REPORTFORMATTER_MCP_TOKEN}' },
    } } },
  }, null, 2)

  async function copy(value, kind) {
    setError('')
    setCopied(null)
    try {
      await navigator.clipboard.writeText(value)
      setCopied(kind)
    } catch {
      setError('Не удалось скопировать. Выделите текст и скопируйте вручную.')
    }
  }

  return <section className="auth-card mcp-connections">
    <h2>Подключения к ИИ</h2>
    <p>Подключите OpenCode к своим отчетам и профилям через MCP. Токен позволяет читать их, запускать проверку и создавать исправленные копии.</p>
    <form onSubmit={async (event) => {
      event.preventDefault(); setBusy(true); setError(''); setCopied(null); setCreated(null)
      try {
        const token = await createMcpToken(name.trim())
        setCreated(token)
        setTokens((current) => [{ id: token.id, name: token.name, prefix: token.prefix, created_at: token.created_at, expires_at: token.expires_at }, ...current])
      } catch (err) { setError(err.message) } finally { setBusy(false) }
    }}>
      <label className="field"><span>Название подключения</span><input value={name} onChange={(event) => setName(event.target.value)} maxLength={100} required /></label>
      <button type="submit" className="btn-secondary" disabled={busy || !name.trim()}>Создать MCP-токен</button>
    </form>
    {created && <div className="mcp-new-token">
      <p>Токен создан на 90 дней и показывается один раз. Сохраните его в переменной окружения <code>REPORTFORMATTER_MCP_TOKEN</code>.</p>
      <label className="field"><span>Новый MCP-токен</span><input type="password" readOnly value={created.token} autoComplete="off" /></label>
      <div className="panel-actions">
        <button type="button" className="btn-secondary" onClick={() => copy(created.token, 'token')}>Скопировать токен</button>
        <button type="button" className="btn-secondary" onClick={() => { setCreated(null); setCopied(null) }}>Скрыть токен</button>
      </div>
      {copied === 'token' && <span role="status">Токен скопирован</span>}
    </div>}
    <ul className="mcp-token-list">{tokens.map((token) => <li key={token.id}>
      <div><strong>{token.name}</strong><p className="hint">{token.prefix}… <span>· До {new Date(token.expires_at + (token.expires_at.endsWith('Z') ? '' : 'Z')).toLocaleDateString('ru-RU')}</span></p></div>
      <button type="button" className="btn-secondary" disabled={busy} onClick={async () => {
        if (!window.confirm(`Отозвать подключение «${token.name}»?`)) return
        setBusy(true); setError('')
        try { await revokeMcpToken(token.id); setTokens((current) => current.filter((item) => item.id !== token.id)); if (created?.id === token.id) setCreated(null) }
        catch (err) { setError(err.message) } finally { setBusy(false) }
      }}>Отозвать</button>
    </li>)}</ul>
    <details><summary>Настройка OpenCode</summary>
      <p>Добавьте сервер в <code>opencode.jsonc</code>. Значение токена храните в окружении, а не в файле проекта.</p>
      <button className="btn-secondary" type="button" onClick={() => copy(config, 'config')}>Скопировать настройки</button>
      {copied === 'config' && <span role="status"> Настройки скопированы</span>}
      <pre className="mcp-config"><code>{config}</code></pre>
      <p>Документы сначала загружаются на сайт. В OpenCode можно попросить найти отчет, проверить его и сформировать исправленный DOCX. Токен не дает доступа к админ-панели.</p>
    </details>
    {error && <p className="status-error" role="alert">{error}</p>}
  </section>
}
