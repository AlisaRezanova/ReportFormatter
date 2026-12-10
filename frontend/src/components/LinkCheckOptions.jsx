import { DEFAULT_CHECKS } from '../profileRequirements.js'

export default function LinkCheckOptions({ value, onChange, legacy = false }) {
  const options = value ?? { ...DEFAULT_CHECKS, ...(legacy ? { figure_numbering: 'continuous', table_numbering: 'continuous' } : {}) }
  function change(key, next) { onChange({ ...options, [key]: next }) }
  return (
    <fieldset className="link-check-options">
      <legend>Проверка структуры и связей</legend>
      <div className="link-check-toggles">
        {Object.entries({ toc: 'Оглавление', bibliography: 'Ссылки на источники', unused_sources: 'Источники без ссылок', formulas: 'Формулы', objects: 'Рисунки и таблицы' }).map(([key, title]) => (
          <label key={key}>
            <input type="checkbox" checked={options[key]} disabled={key === 'unused_sources' && !options.bibliography}
              onChange={(event) => change(key, event.target.checked)} /> {title}
          </label>
        ))}
      </div>
      <div className="link-number-options">
        {Object.entries({ figure_numbering: 'Нумерация рисунков', table_numbering: 'Нумерация таблиц', formula_numbering: 'Нумерация формул' }).map(([key, title]) => (
          <label className="field" key={key}>
            <span>{title}</span>
            <select value={options[key]} disabled={key === 'formula_numbering' ? !options.formulas : !options.objects}
              onChange={(event) => change(key, event.target.value)}>
              <option value="unspecified">Схема не задана</option>
              <option value="continuous">Сквозная: 1, 2, 3</option>
              <option value="section">По разделам: 1.1, 1.2</option>
            </select>
          </label>
        ))}
      </div>
      <p className="hint">Номера страниц оглавления не проверяются. Новые нарушения связей требуют ручного исправления.</p>
    </fieldset>
  )
}
