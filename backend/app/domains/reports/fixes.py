import re

from app.domains.rules.profile import PARAMETERS, Requirement, value_problem


def manual_requirement(parameter, expected):
    key = parameter.removeprefix('heading_').removeprefix('code_')
    if key not in PARAMETERS:
        raise ValueError('Этот параметр не поддерживает ручное исправление')
    unit = PARAMETERS[key][0]
    value = expected.strip()
    if key in ('bold', 'italic'):
        value = {'да': True, 'нет': False, 'полужирный': True}.get(value.lower())
    elif key == 'alignment':
        value = {'по центру': 'center', 'по ширине': 'both', 'по левому краю': 'left',
                 'по правому краю': 'right'}.get(value.lower(), value)
    elif unit:
        if key == 'line_spacing' and value.endswith(('pt', 'пт')):
            unit = 'pt'
        suffix = {'pt': 'pt|пт', 'cm': 'cm|см', 'multiple': 'multiple'}[unit]
        try:
            value = float(re.sub(rf'\s*({suffix})$', '', value).replace(',', '.'))
        except ValueError:
            raise ValueError(f'Введите число в единицах {unit}') from None
    item = Requirement(id='manual', scope='page' if key.startswith('margin_') else 'body',
                       parameter=key, value=value, unit=unit, decision='accept')
    problem = value_problem(item)
    if problem:
        raise ValueError(problem)
    return item.model_dump()


class Fixes:
    def __init__(self, excluded=(), section_offset=0):
        self.section_offset = section_offset
        self.excluded = {tuple(entry) for entry in excluded or ()}

    def allows(self, key, location, expected=None):
        return (key, location, None) not in self.excluded and (key, location, expected) not in self.excluded
