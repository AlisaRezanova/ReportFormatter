export const SCOPES = {
  page: 'Страница', body: 'Основной текст', heading_1: 'Заголовок 1 уровня',
  heading_2: 'Заголовок 2 уровня', heading_3: 'Заголовок 3 уровня',
}
export const PARAMETERS = {
  margin_left: ['Левое поле', 'cm'], margin_right: ['Правое поле', 'cm'],
  margin_top: ['Верхнее поле', 'cm'], margin_bottom: ['Нижнее поле', 'cm'],
  font_name: ['Шрифт', ''], font_size: ['Размер шрифта', 'pt'], bold: ['Полужирный', ''],
  italic: ['Курсив', ''], alignment: ['Выравнивание', ''], first_line_indent: ['Абзацный отступ', 'cm'],
  line_spacing: ['Межстрочный интервал', 'multiple'], space_before: ['Перед абзацем', 'pt'], space_after: ['После абзаца', 'pt'],
}
export const MODALITIES = {
  mandatory: 'Обязательное', recommendation: 'Рекомендация', example: 'Пример',
  observation: 'Наблюдение образца', uncertain: 'Неоднозначное',
}
export const UNITS = { '': 'Без единицы', cm: 'см', pt: 'пт', multiple: 'Кратный' }
export function scopeLabel(scope) {
  return SCOPES[scope] ?? {
    table: 'Таблицы', tables: 'Таблицы', figure_caption: 'Подписи рисунков', table_caption: 'Подписи таблиц',
    captions: 'Подписи', code: 'Листинги', listing: 'Листинги', formulas: 'Формулы', bibliography: 'Библиография',
  }[scope] ?? (/[А-Яа-я]/.test(scope) ? scope : 'Другая область')
}
export const DEFAULT_CHECKS = {
  toc: true, bibliography: true, unused_sources: false, formulas: true, objects: true,
  figure_numbering: 'unspecified', table_numbering: 'unspecified', formula_numbering: 'unspecified',
}
export function isSupported(item) {
  return Object.hasOwn(SCOPES, item.scope) && Object.hasOwn(PARAMETERS, item.parameter)
    && ((item.scope === 'page') === item.parameter.startsWith('margin_'))
}
export function conflictingKeys(items) {
  const groups = new Map()
  for (const item of items) {
    if (item.decision === 'reject' || !isSupported(item)) continue
    const key = `${item.scope}/${item.parameter}`
    if (!groups.has(key)) groups.set(key, new Set())
    groups.get(key).add(JSON.stringify([item.value, item.unit]))
  }
  return new Set([...groups].filter(([, values]) => values.size > 1).map(([key]) => key))
}
