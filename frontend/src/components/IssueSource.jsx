import { useEffect, useId, useRef, useState } from 'react'

const titles = {
  rules: 'Автопроверка',
  qwen: 'С участием Qwen',
  manual: 'Вручную',
  unknown: 'Источник не записан. Запустите проверку еще раз.',
}

function getSource(issue) {
  if (!issue.automatic) return 'manual'
  if (issue.llm_assisted == null) return 'unknown'
  return issue.llm_assisted ? 'qwen' : 'rules'
}

export default function IssueSource({ issue }) {
  const source = getSource(issue)
  const id = useId()
  const buttonRef = useRef(null)
  const tooltipRef = useRef(null)
  const [open, setOpen] = useState(false)

  useEffect(() => {
    if (!open) return
    const close = () => tooltipRef.current?.hidePopover()
    window.addEventListener('scroll', close, true)
    window.addEventListener('resize', close)
    return () => {
      window.removeEventListener('scroll', close, true)
      window.removeEventListener('resize', close)
    }
  }, [open])

  function show() {
    const tooltip = tooltipRef.current
    const bounds = buttonRef.current.getBoundingClientRect()
    tooltip.showPopover()
    const left = Math.min(bounds.left, document.documentElement.clientWidth - tooltip.offsetWidth - 8)
    const top = bounds.bottom + tooltip.offsetHeight + 8 > window.innerHeight
      ? bounds.top - tooltip.offsetHeight
      : bounds.bottom
    tooltip.style.left = `${Math.max(8, left)}px`
    tooltip.style.top = `${Math.max(8, top)}px`
  }

  return (
    <span className="issue-source" onPointerLeave={() => {
      if (!buttonRef.current.matches(':focus-visible')) tooltipRef.current.hidePopover()
    }}>
      <button
        type="button"
        className={`issue-source-button issue-source-button--${source}`}
        aria-label="Источник замечания"
        aria-describedby={id}
        ref={buttonRef}
        onPointerEnter={(event) => { if (event.pointerType !== 'touch') show() }}
        onFocus={show}
        onBlur={() => tooltipRef.current.hidePopover()}
        onClick={show}
      />
      <span
        id={id}
        ref={tooltipRef}
        className="issue-source-tooltip"
        role="tooltip"
        popover="auto"
        onToggle={(event) => setOpen(event.newState === 'open')}
      >
        {titles[source]}
      </span>
    </span>
  )
}
