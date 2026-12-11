import { useEffect, useRef, useState } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { confirmRuleDraft, extractRule, getRule, getRuleDraft, reviewRule, saveRuleDraft } from '../api.js'
import LinkCheckOptions from '../components/LinkCheckOptions.jsx'
import { conflictingKeys, DEFAULT_CHECKS, isSupported, MODALITIES, PARAMETERS, SCOPES, scopeLabel, UNITS } from '../profileRequirements.js'
import { folderFromParams } from '../folders.js'

export default function RuleReviewPage() {
  const { draftId, profileId } = useParams()
  const key = draftId ? `draft-${draftId}` : profileId ? `profile-${profileId}` : 'new'
  return <Review key={key} draftId={draftId} profileId={profileId} />
}

function Review({ draftId, profileId }) {
  const navigate = useNavigate()
  const [params] = useSearchParams()
  const [document, setDocument] = useState(null)
  const folderId = document ? document.folder_id : folderFromParams(params)
  const rulesUrl = `/rules${folderId == null ? '' : `?folder=${folderId}`}`
  const [sourceKind, setSourceKind] = useState('method')
  const [file, setFile] = useState(null)
  const [name, setName] = useState('')
  const [items, setItems] = useState([])
  const [checks, setChecks] = useState(DEFAULT_CHECKS)
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')
  const [busy, setBusy] = useState(null)
  const [filter, setFilter] = useState('all')
  const [dirty, setDirty] = useState(false)
  const inputRef = useRef(null)
  const [dragging, setDragging] = useState(false)
  const formats = sourceKind === 'method' ? 'DOCX или PDF' : 'DOCX'

  function chooseFile(files) {
    if (busy || !files.length) return
    const candidate = files[0]
    setFile(null)
    if (files.length !== 1) return setError('Выберите один файл')
    if (!/\.docx$/i.test(candidate.name) && !(sourceKind === 'method' && /\.pdf$/i.test(candidate.name))) {
      return setError(`Выберите файл ${formats}`)
    }
    if (candidate.size > 32 * 1024 * 1024) return setError('Размер источника не должен превышать 32 МБ')
    setError('')
    setFile(candidate)
  }

  useEffect(() => {
    if (!draftId && !profileId) return
    let active = true
    ;(draftId ? getRuleDraft(draftId) : getRule(profileId))
      .then((data) => {
        if (!active) return
        if (data.requirements == null) throw new Error('Этот профиль редактируется в обычной форме')
        setDocument(data)
        setName(data.name)
        setItems(data.requirements)
        setChecks(data.checks ?? DEFAULT_CHECKS)
      })
      .catch((err) => { if (active) setError(err.message) })
    return () => { active = false }
  }, [draftId, profileId])

  useEffect(() => {
    if (!dirty) return
    const guard = (event) => { event.preventDefault(); event.returnValue = '' }
    window.addEventListener('beforeunload', guard)
    return () => window.removeEventListener('beforeunload', guard)
  }, [dirty])

  async function run(action, work) {
    setBusy(action); setError(''); setMessage('')
    try { await work() } catch (err) { setError(err.message) } finally { setBusy(null) }
  }

  function changeItem(id, patch) {
    setDirty(true)
    setItems((current) => current.map((item) => item.id === id
      ? { ...item, decision: 'pending', ...patch } : item))
  }

  async function upload(event) {
    event.preventDefault()
    if (!file) { setError('Выберите файл'); return }
    await run('extract', async () => {
      const data = await extractRule(file, sourceKind, folderId)
      navigate(`/rules/drafts/${data.id}`)
    })
  }

  const conflicts = conflictingKeys(items)
  const pending = items.filter((item) => item.decision === 'pending').length
  const accepted = items.filter((item) => item.decision === 'accept' && isSupported(item)).length
  const unsupported = items.filter((item) => !isSupported(item)).length
  const acceptedConflicts = conflictingKeys(items.filter((item) => item.decision === 'accept'))
  const visible = items.filter((item) => filter === 'all'
    || (filter === 'pending' && item.decision === 'pending')
    || (filter === 'unsupported' && !isSupported(item))
    || (filter === 'conflicts' && conflicts.has(`${item.scope}/${item.parameter}`)))

  function payload() { return { name: name.trim(), requirements: items, checks } }

  function save(confirm) {
    if (!name.trim()) { setError('Введите название профиля'); return }
    if (confirm && (pending || acceptedConflicts.size || !accepted)) {
      setError('Примите или исключите каждое предложение, разрешите конфликты и примите хотя бы одно поддерживаемое правило')
      return
    }
    return run(confirm ? 'confirm' : 'save', async () => {
      if (confirm) {
        await (profileId ? reviewRule(profileId, payload()) : confirmRuleDraft(draftId, payload()))
        setDirty(false)
        navigate(rulesUrl)
      } else {
        await saveRuleDraft(draftId, payload())
        setDirty(false)
        setMessage('Черновик сохранен. К нему можно вернуться со страницы правил')
      }
    })
  }

  return (
    <main className={draftId || profileId ? 'profile-review' : 'profile-review profile-import'}>
      <Link className="rules-back" to={rulesUrl} onClick={(event) => {
        if (dirty && !window.confirm('Есть несохраненные изменения. Покинуть страницу?')) event.preventDefault()
      }}>Все правила</Link>
      <h1>{profileId ? 'Проверить и изменить профиль' : document ? 'Проверьте извлеченные требования' : 'Создать профиль из файла'}</h1>
      {!draftId && !profileId ? (
        <form className="profile-upload" onSubmit={upload}>
          <fieldset disabled={busy !== null}>
            <legend>Источник требований</legend>
            {[['method', 'Методичка', 'DOCX или PDF'], ['sample', 'Оформленный образец', 'DOCX']].map(([kind, title, type]) => (
              <label key={kind}>
                <input type="radio" name="sourceKind" value={kind} checked={sourceKind === kind}
                  onChange={() => { setSourceKind(kind); setFile(null); setError('') }} />
                <span><strong>{title}</strong><span className="hint">{type}</span></span>
              </label>
            ))}
          </fieldset>
          <p className="hint">{sourceKind === 'method'
            ? 'Для разбора методички нужна работающая модель ИИ. Сканы не поддерживаются.'
            : 'Требования определяются по оформлению документа. Модель ИИ не нужна.'}</p>
          <div className={dragging ? 'dropzone is-dragging' : 'dropzone'}
            onDragOver={(event) => { event.preventDefault(); if (!busy) setDragging(true) }}
            onDragLeave={(event) => { if (!event.currentTarget.contains(event.relatedTarget)) setDragging(false) }}
            onDrop={(event) => {
              event.preventDefault()
              setDragging(false)
              chooseFile(event.dataTransfer.files)
            }}>
            <input ref={inputRef} hidden type="file" accept={sourceKind === 'method' ? '.docx,.pdf' : '.docx'}
              onChange={(event) => { chooseFile(event.target.files); event.target.value = '' }} />
            <strong className="file-name" aria-live="polite">{file?.name ?? 'Перетащите файл сюда'}</strong>
            <span className="hint">{formats} · до 32 МБ</span>
            <button type="button" className="btn-secondary" disabled={busy !== null} onClick={() => inputRef.current.click()}>
              {file ? 'Выбрать другой файл' : 'Выбрать файл'}
            </button>
          </div>
          <p className="hint">После разбора вы сможете проверить и подтвердить каждое требование.</p>
          <button type="submit" className="btn-primary" disabled={busy !== null || !file}>{busy === 'extract' ? 'Извлекаем требования…' : 'Разобрать файл'}</button>
          {busy === 'extract' && <p role="status">Разбор может занять несколько минут. Оставьте страницу открытой.</p>}
        </form>
      ) : !document && !error ? <p role="status">Загружаем требования…</p> : document && (
        <>
          <p>Источник: <strong>{document.source_name}</strong>. Проверяются и исправляются только принятые поддерживаемые параметры. Незаданные свойства сохраняются.</p>
          {document.warnings?.length > 0 && <details className="profile-warnings" open>
            <summary>Ограничения разбора ({document.warnings.length})</summary>
            <ul>{document.warnings.map((warning, index) => <li key={index}>{warning}</li>)}</ul>
          </details>}
          <fieldset disabled={busy !== null} className="profile-fields">
            <label className="field profile-name"><span>Название профиля</span><input value={name} maxLength={200} onChange={(event) => { setName(event.target.value); setDirty(true) }} /></label>
            <div className="profile-summary" role="status">
              <span>Ожидают решения: <strong>{pending}</strong></span>
              <span>Приняты для проверки: <strong>{accepted}</strong></span>
              <span>Не поддерживаются: <strong>{unsupported}</strong></span>
              <span>Групп с разными значениями: <strong>{conflicts.size}</strong></span>
            </div>
            <label className="field profile-filter"><span>Показать предложения</span>
              <select value={filter} onChange={(event) => setFilter(event.target.value)}>
                <option value="all">Все ({items.length})</option><option value="pending">Ожидают решения</option>
                <option value="conflicts">Разные значения</option><option value="unsupported">Без автоматической проверки</option>
              </select>
            </label>
            <p className="hint requirements-mobile-hint">Таблицу можно прокручивать по горизонтали</p>
            <div className="requirements-scroll" role="region" aria-label="Предложенные требования" tabIndex={0}>
              <table className="requirements-table">
                <caption>Проверьте область применения, значение и источник, затем примите или исключите предложение</caption>
                <thead><tr><th>Область и параметр</th><th>Значение</th><th>Основание и источник</th><th>Ваше решение</th></tr></thead>
                <tbody>{visible.map((item) => {
                  const supported = isSupported(item)
                  const conflict = conflicts.has(`${item.scope}/${item.parameter}`)
                  return <tr key={item.id} className={item.decision === 'reject' ? 'requirement-rejected' : ''}>
                    <td>
                      <label className="field"><span className="sr-only">Область {item.id}</span>
                        <select value={item.scope} onChange={(event) => changeItem(item.id, { scope: event.target.value })}>
                          {!Object.hasOwn(SCOPES, item.scope) && <option value={item.scope}>{scopeLabel(item.scope)}</option>}
                          {Object.entries(SCOPES).map(([key, title]) => <option value={key} key={key}>{title}</option>)}
                        </select>
                      </label>
                      <label className="field"><span className="sr-only">Параметр {item.id}</span>
                        <select value={item.parameter} onChange={(event) => changeItem(item.id, { parameter: event.target.value, unit: PARAMETERS[event.target.value][1], value: null })}>
                          {!Object.hasOwn(PARAMETERS, item.parameter) && <option value={item.parameter}>{/[А-Яа-я]/.test(item.parameter) ? item.parameter : 'Другое требование'}</option>}
                          {Object.entries(PARAMETERS).map(([key, [title]]) => <option value={key} key={key}>{title}</option>)}
                        </select>
                      </label>
                      {!supported && <p className="hint">ⓘ Автоматическая проверка не поддерживается</p>}
                      {conflict && <p className="status-error">⚠ Разные значения. Оставьте одно или исправьте предложения</p>}
                    </td>
                    <td>
                      <ValueInput item={item} onChange={(value) => changeItem(item.id, { value })} />
                      <label className="field"><span className="sr-only">Единица {item.id}</span>
                        <select value={item.unit} onChange={(event) => changeItem(item.id, { unit: event.target.value })}>
                          {!Object.hasOwn(UNITS, item.unit) && <option value={item.unit}>{item.unit}</option>}
                          {Object.entries(UNITS).map(([key, title]) => <option value={key} key={key}>{title}</option>)}
                        </select>
                      </label>
                    </td>
                    <td><span className="badge">{MODALITIES[item.modality]}</span>
                      {item.note && <p className="hint">{item.note}</p>}
                      {item.sources.length ? <details><summary>Источник ({item.sources.length})</summary>
                        {item.sources.map((source, index) => <div key={index} className="requirement-source"><strong>{source.location}</strong><blockquote>{source.quote}</blockquote></div>)}
                      </details> : <p className="hint">Задано вручную</p>}
                    </td>
                    <td><label className="field"><span className="sr-only">Решение {item.id}</span>
                      <select aria-label={`Решение ${item.id}`} value={item.decision} onChange={(event) => changeItem(item.id, { decision: event.target.value })}>
                        <option value="pending">Ожидает решения</option><option value="accept">{supported ? 'Принять' : 'Сохранить как заметку'}</option><option value="reject">Исключить</option>
                      </select>
                    </label></td>
                  </tr>
                })}</tbody>
              </table>
              {!visible.length && <p>Предложений с этим статусом нет</p>}
            </div>
            <button type="button" className="btn-secondary" onClick={() => {
              setItems((current) => [...current, { id: `manual-${crypto.randomUUID()}`, scope: 'body', parameter: 'font_size', value: null,
                unit: 'pt', modality: 'mandatory', decision: 'pending', sources: [], note: '' }])
              setFilter('all'); setDirty(true)
            }}>Добавить требование вручную</button>
            <LinkCheckOptions value={checks} onChange={(value) => { setChecks(value); setDirty(true) }} />
            <div className="profile-save-actions">
              {!profileId && <button type="button" className="btn-secondary" onClick={() => save(false)}>Сохранить черновик</button>}
              <button type="button" className="btn-primary" onClick={() => save(true)}>{busy === 'confirm' ? 'Сохраняем…' : profileId ? 'Подтвердить изменения' : 'Подтвердить и сохранить профиль'}</button>
            </div>
            {profileId && <p className="hint">После изменения профиля связанные отчеты потребуется проверить заново.</p>}
          </fieldset>
        </>
      )}
      {message && <p className="status-ok" role="status">{message}</p>}
      {error && <p className="status-error" role="alert">{error}</p>}
    </main>
  )
}

function ValueInput({ item, onChange }) {
  const label = `Значение ${item.id}`
  if (['bold', 'italic'].includes(item.parameter)) return <select aria-label={label} value={item.value === true ? 'true' : item.value === false ? 'false' : ''}
    onChange={(event) => onChange(event.target.value === '' ? null : event.target.value === 'true')}>
    <option value="">Не задано</option><option value="true">Да</option><option value="false">Нет</option>
  </select>
  if (item.parameter === 'alignment') return <select aria-label={label} value={item.value ?? ''} onChange={(event) => onChange(event.target.value || null)}>
    <option value="">Не задано</option><option value="left">По левому краю</option><option value="right">По правому краю</option><option value="center">По центру</option><option value="both">По ширине</option>
    {item.value && !['left', 'right', 'center', 'both'].includes(item.value) && <option value={item.value}>{String(item.value)}</option>}
  </select>
  const numeric = Object.hasOwn(PARAMETERS, item.parameter) && item.parameter !== 'font_name'
  return <input aria-label={label} value={item.value ?? ''} inputMode={numeric ? 'decimal' : 'text'} onChange={(event) => {
    const raw = event.target.value
    const number = Number(raw.replace(',', '.'))
    onChange(raw === '' ? null : numeric && Number.isFinite(number) ? number : raw)
  }} />
}
