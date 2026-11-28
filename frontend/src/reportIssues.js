const PARAM_LABELS = {
  margin_left: 'Левое поле',
  margin_right: 'Правое поле',
  margin_top: 'Верхнее поле',
  margin_bottom: 'Нижнее поле',
  font_name: 'Шрифт',
  font_size: 'Размер шрифта',
  line_spacing: 'Межстрочный интервал',
  space_before: 'Интервал перед абзацем',
  space_after: 'Интервал после абзаца',
  text_color: 'Цвет текста',
  first_line_indent: 'Абзацный отступ',
  code_font_name: 'Шрифт кода',
  code_font_size: 'Кегль кода',
  code_line_spacing: 'Межстрочный интервал кода',
  code_first_line_indent: 'Абзацный отступ кода',
  alignment: 'Выравнивание',
  heading_font_name: 'Шрифт заголовка',
  heading_font_size: 'Размер шрифта заголовка',
  heading_bold: 'Начертание заголовка',
  heading_number: 'Номер заголовка',
  section_title: 'Название раздела',
  required_section: 'Обязательный раздел',
  section_spacing: 'Пустой абзац между блоками',
  page_number: 'Нумерация страниц',
  paragraph_role: 'Назначение абзаца',
  caption_missing: 'Отсутствует подпись',
  caption_number: 'Оформление подписи',
  caption_duplicate: 'Повторяющийся номер подписи',
  caption_position: 'Расположение подписи',
  reference_format: 'Оформление ссылки',
  reference_target: 'Объект ссылки',
  reference_missing: 'Отсутствует ссылка',
}

export const REQUIRED_SECTION_LABELS = {
  objective: 'Цель работы',
  conclusions: 'Выводы',
}

export function getIssueParameterLabel(parameter) {
  return Object.hasOwn(PARAM_LABELS, parameter) ? PARAM_LABELS[parameter] : parameter
}
