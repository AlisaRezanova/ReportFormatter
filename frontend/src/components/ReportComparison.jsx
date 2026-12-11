import Modal from './Modal.jsx'
import { getIssueParameterLabel } from '../reportIssues.js'

export default function ReportComparison({ result, onClose }) {
  return (
    <Modal open={Boolean(result)} onClose={onClose} labelledBy="comparison-title">
      {result && <div className="rule-form">
        <h2 id="comparison-title">Проверка исправленной копии</h2>
        <p className="rule-form-wide">
          Замечаний по профилю в исходнике <strong>{result.before}</strong>, в копии <strong>{result.after}</strong>.
        </p>
        <p className="hint rule-form-wide">
          Обе версии проверены без ИИ. Ручные исключения и ограничения проверки в подсчет не входят.
          Если ручная правка расходится с профилем, проверка покажет расхождение.
        </p>
        {result.groups.map(({ parameter, before, after, examples }) => (
          <details className="rule-form-wide comparison-row" key={parameter} open={after > before}>
            <summary>
              <strong>{getIssueParameterLabel(parameter)}</strong>
              <span>{before} → {after}</span>
            </summary>
            {!after && <p>В копии замечаний по этому параметру нет.</p>}
            {examples.map((item, index) => (
              <p key={index}>{item.location}. Сейчас {item.actual}, нужно {item.expected}.</p>
            ))}
            {after > examples.length && <p className="hint">Показаны первые пять замечаний.</p>}
          </details>
        ))}
        <div className="rule-form-actions rule-form-wide">
          <button type="button" className="btn-secondary" onClick={onClose}>Закрыть</button>
        </div>
      </div>}
    </Modal>
  )
}
