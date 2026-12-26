// Поведение поля даты (PLAN-002, «Поле выбора даты», FR-148); внешний файл из-за CSP.
// Обработчики — на document (делегирование), чтобы работала и сетка, пришедшая по HTMX.
(function () {
  var GRID_URL = '/ui/date-picker/?month=';
  var MIN_YEAR = 1900;
  var MAX_YEAR = 2100;
  var CONTROLS = ['data-datefield-prev', 'data-datefield-next', 'data-datefield-month', 'data-datefield-year'];
  var pendingControl = null; // зацепка элемента управления сетки, который надо вернуть в фокус после подмены
  var pendingFocus = null; // ГГГГ-ММ-ДД: на какой день встать после загрузки соседнего месяца

  function pad(number, length) {
    var text = String(number);
    while (text.length < length) {
      text = '0' + text;
    }
    return text;
  }

  function iso(year, month, day) {
    return pad(year, 4) + '-' + pad(month, 2) + '-' + pad(day, 2);
  }

  function daysIn(year, month) {
    return new Date(Date.UTC(year, month, 0)).getUTCDate();
  }

  /* Дата из текста поля: ДД.ММ.ГГГГ или ГГГГ-ММ-ДД; неверная — null. */
  function parseText(text) {
    var value = (text || '').trim();
    var found = /^(\d{1,2})\.(\d{1,2})\.(\d{4})$/.exec(value);
    var parts = null;
    if (found) {
      parts = [Number(found[3]), Number(found[2]), Number(found[1])];
    } else {
      found = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value);
      if (found) {
        parts = [Number(found[1]), Number(found[2]), Number(found[3])];
      }
    }
    if (!parts || parts[1] < 1 || parts[1] > 12 || parts[2] < 1 || parts[2] > daysIn(parts[0], parts[1])) {
      return null;
    }
    return { year: parts[0], month: parts[1], day: parts[2] };
  }

  function parseIso(text) {
    return parseText(text);
  }

  function fieldParts(wrapper) {
    return {
      input: wrapper.querySelector('[data-datefield-input]'),
      opener: wrapper.querySelector('[data-datefield-open]'),
      picker: wrapper.querySelector('[data-datefield-picker]')
    };
  }

  function shownGrid(wrapper) {
    return wrapper.querySelector('[data-datefield-grid]');
  }

  function rangeKind(wrapper) {
    var source = wrapper.getAttribute('data-datefield-range');
    if (!source) {
      return null;
    }
    var form = wrapper.closest('form');
    var field = form ? form.querySelector('[name="' + source + '"]') : null;
    var kind = field ? field.value : '';
    return ['day', 'week', 'month', 'year', 'custom'].indexOf(kind) >= 0 ? kind : null;
  }

  function formatDay(value) {
    var parts = parseText(value);
    return parts ? pad(parts.day, 2) + '.' + pad(parts.month, 2) + '.' + pad(parts.year, 4) : '';
  }

  function formatIntervals(intervals) {
    return intervals.map(function (item) {
      var start = formatDay(item[0]);
      var end = formatDay(item[1]);
      return start === end ? start : start + ' — ' + end;
    }).join(', ');
  }

  function shiftIso(value, delta) {
    var parts = parseText(value);
    if (!parts) {
      return null;
    }
    var moved = shiftDays(parts, delta);
    return moved ? iso(moved.year, moved.month, moved.day) : null;
  }

  function mergeIntervals(intervals) {
    var sorted = intervals.filter(function (item) {
      return item && item[0] && item[1];
    }).map(function (item) {
      return item[0] <= item[1] ? [item[0], item[1]] : [item[1], item[0]];
    }).sort(function (a, b) {
      return a[0] < b[0] ? -1 : (a[0] > b[0] ? 1 : 0);
    });
    var merged = [];
    sorted.forEach(function (item) {
      if (!merged.length) {
        merged.push([item[0], item[1]]);
        return;
      }
      var last = merged[merged.length - 1];
      var next = shiftIso(last[1], 1);
      if (item[0] <= last[1] || (next && item[0] === next)) {
        if (item[1] > last[1]) {
          last[1] = item[1];
        }
      } else {
        merged.push([item[0], item[1]]);
      }
    });
    return merged;
  }

  function parseDateList(text) {
    var value = (text || '').trim();
    if (!value) {
      return [];
    }
    var intervals = [];
    value.split(/[,;]/).forEach(function (chunk) {
      var tokens = [];
      var match;
      var expression = /\d{1,2}\.\d{1,2}\.\d{4}|\d{4}-\d{2}-\d{2}/g;
      while ((match = expression.exec(chunk))) {
        var parts = parseText(match[0]);
        if (parts) {
          tokens.push(iso(parts.year, parts.month, parts.day));
        }
      }
      if (tokens.length === 1) {
        intervals.push([tokens[0], tokens[0]]);
      } else if (tokens.length === 2) {
        intervals.push(tokens[0] <= tokens[1] ? [tokens[0], tokens[1]] : [tokens[1], tokens[0]]);
      }
    });
    return mergeIntervals(intervals);
  }

  function inIntervals(dateIso, intervals) {
    return intervals.some(function (item) {
      return dateIso >= item[0] && dateIso <= item[1];
    });
  }

  function toggleDay(intervals, dateIso) {
    var result = [];
    var found = false;
    intervals.forEach(function (item) {
      if (dateIso < item[0] || dateIso > item[1]) {
        result.push([item[0], item[1]]);
        return;
      }
      found = true;
      var before = shiftIso(dateIso, -1);
      var after = shiftIso(dateIso, 1);
      if (item[0] < dateIso && before) {
        result.push([item[0], before]);
      }
      if (dateIso < item[1] && after) {
        result.push([after, item[1]]);
      }
    });
    if (!found) {
      result.push([dateIso, dateIso]);
    }
    return mergeIntervals(result);
  }

  function rangeBounds(kind, chosen) {
    if (kind === 'week') {
      var weekday = (new Date(Date.UTC(chosen.year, chosen.month - 1, chosen.day)).getUTCDay() + 6) % 7;
      var start = shiftDays(chosen, -weekday);
      var end = shiftDays(chosen, 6 - weekday);
      return start && end ? {start: iso(start.year, start.month, start.day),
                             end: iso(end.year, end.month, end.day)} : null;
    }
    if (kind === 'month') {
      return {start: iso(chosen.year, chosen.month, 1),
              end: iso(chosen.year, chosen.month, daysIn(chosen.year, chosen.month))};
    }
    if (kind === 'year') {
      return {start: iso(chosen.year, 1, 1), end: iso(chosen.year, 12, 31)};
    }
    return null;
  }

  /* Выбранный день/интервал по значению поля; произвольный режим — несколько интервалов. */
  function markSelected(wrapper) {
    var grid = shownGrid(wrapper);
    var parts = fieldParts(wrapper);
    if (!grid || !parts.input) {
      return;
    }
    var kind = rangeKind(wrapper);
    var intervals = parseDateList(parts.input.value);
    var chosen = intervals.length ? parseIso(intervals[0][0]) : null;
    var chosenIso = chosen ? iso(chosen.year, chosen.month, chosen.day) : '';
    if (kind === 'custom') {
      grid.querySelectorAll('button[data-date]').forEach(function (button) {
        var date = button.getAttribute('data-date');
        var selected = inIntervals(date, intervals);
        button.setAttribute('aria-pressed', selected ? 'true' : 'false');
        button.classList.toggle('date-day-range', selected);
        button.classList.toggle('date-day-range-start', false);
        button.classList.toggle('date-day-selected', selected);
      });
      if (intervals.length && !wrapper._datefieldAnchor) {
        wrapper._datefieldAnchor = intervals[intervals.length - 1][1];
      }
      return;
    }
    var range = kind && chosen ? rangeBounds(kind, chosen) : null;
    grid.querySelectorAll('button[data-date]').forEach(function (button) {
      var date = button.getAttribute('data-date');
      var inRange = !!range && date >= range.start && date <= range.end;
      button.setAttribute('aria-pressed', (range ? inRange : date === chosenIso) ? 'true' : 'false');
      button.classList.toggle('date-day-range', inRange);
      button.classList.toggle('date-day-range-start', inRange && date === chosenIso);
      button.classList.toggle('date-day-selected', false);
    });
  }

  function focusDay(grid, dateIso) {
    var button = grid.querySelector('button[data-date="' + dateIso + '"]');
    if (button) {
      button.focus();
    }
    return !!button;
  }

  /* Фокус при открытии: выбранный день, иначе сегодняшний (если он в месяце), иначе 1-е число. */
  function focusInitial(grid) {
    var pressed = grid.querySelector('button[data-date][aria-pressed="true"]');
    if (pressed) {
      pressed.focus();
      return;
    }
    var today = grid.getAttribute('data-today');
    if (today && focusDay(grid, today)) {
      return;
    }
    focusDay(grid, grid.getAttribute('data-month') + '-01');
  }

  function openPicker(wrapper) {
    var parts = fieldParts(wrapper);
    parts.picker.hidden = false;
    parts.opener.setAttribute('aria-expanded', 'true');
  }

  function closePicker(wrapper, focusTarget) {
    var parts = fieldParts(wrapper);
    parts.picker.hidden = true;
    parts.picker.replaceChildren();
    parts.opener.setAttribute('aria-expanded', 'false');
    pendingFocus = null;
    pendingControl = null;
    if (focusTarget === 'opener') {
      parts.opener.focus();
    } else if (focusTarget === 'input') {
      parts.input.focus();
    }
  }

  function choose(wrapper, dateIso) {
    var date = parseIso(dateIso);
    var parts = fieldParts(wrapper);
    if (!date || !parts.input) {
      return;
    }
    var kind = rangeKind(wrapper);
    if (kind && kind !== 'custom') {
      var bounds = rangeBounds(kind, date);
      parts.input.value = bounds ? formatIntervals([[bounds.start, bounds.end]]) : formatDay(dateIso);
    } else {
      parts.input.value = formatDay(dateIso);
      if (kind === 'custom') {
        wrapper._datefieldAnchor = dateIso;
      }
    }
    parts.input.dispatchEvent(new Event('input', { bubbles: true }));
    parts.input.dispatchEvent(new Event('change', { bubbles: true }));
    closePicker(wrapper, 'input');
  }

  function selectCustom(wrapper, dateIso, shift, ctrl) {
    var parts = fieldParts(wrapper);
    if (!parts.input) {
      return;
    }
    var intervals = parseDateList(parts.input.value);
    var anchor = wrapper._datefieldAnchor;
    if (shift) {
      if (!anchor) {
        anchor = dateIso;
      }
      var range = anchor <= dateIso ? [[anchor, dateIso]] : [[dateIso, anchor]];
      intervals = ctrl ? mergeIntervals(intervals.concat(range)) : range;
      wrapper._datefieldAnchor = anchor;
    } else if (ctrl) {
      intervals = toggleDay(intervals, dateIso);
      wrapper._datefieldAnchor = dateIso;
    } else {
      intervals = [[dateIso, dateIso]];
      wrapper._datefieldAnchor = dateIso;
    }
    parts.input.value = formatIntervals(intervals);
    parts.input.dispatchEvent(new Event('input', { bubbles: true }));
    parts.input.dispatchEvent(new Event('change', { bubbles: true }));
    markSelected(wrapper);
  }

  function loadMonth(wrapper, year, month) {
    var parts = fieldParts(wrapper);
    window.htmx.ajax('GET', GRID_URL + pad(year, 4) + '-' + pad(month, 2), { target: parts.picker, swap: 'innerHTML' });
  }

  /* Дата на `shift` дней от `date`; null, если выходит за 1900…2100. */
  function shiftDays(date, shift) {
    var moved = new Date(Date.UTC(date.year, date.month - 1, date.day + shift));
    return fromUtc(moved);
  }

  function fromUtc(moved) {
    var year = moved.getUTCFullYear();
    if (year < MIN_YEAR || year > MAX_YEAR) {
      return null;
    }
    return { year: year, month: moved.getUTCMonth() + 1, day: moved.getUTCDate() };
  }

  /* PageUp и PageDown: тот же день соседнего месяца или его последний день. */
  function shiftMonths(date, shift) {
    var index = date.year * 12 + date.month - 1 + shift;
    var year = Math.floor(index / 12);
    var month = index % 12 + 1;
    if (year < MIN_YEAR || year > MAX_YEAR) {
      return null;
    }
    return { year: year, month: month, day: Math.min(date.day, daysIn(year, month)) };
  }

  function weekday(date) {
    return (new Date(Date.UTC(date.year, date.month - 1, date.day)).getUTCDay() + 6) % 7; // 0 — понедельник
  }

  function target(date, key) {
    switch (key) {
      case 'ArrowLeft': return shiftDays(date, -1);
      case 'ArrowRight': return shiftDays(date, 1);
      case 'ArrowUp': return shiftDays(date, -7);
      case 'ArrowDown': return shiftDays(date, 7);
      case 'PageUp': return shiftMonths(date, -1);
      case 'PageDown': return shiftMonths(date, 1);
      case 'Home': return shiftDays(date, -weekday(date));
      case 'End': return shiftDays(date, 6 - weekday(date));
      default: return null;
    }
  }

  function moveFocus(wrapper, grid, next) {
    var nextIso = iso(next.year, next.month, next.day);
    if (!focusDay(grid, nextIso)) {
      pendingFocus = nextIso;
      loadMonth(wrapper, next.year, next.month);
    }
  }

  document.addEventListener('keydown', function (event) {
    var key = event.key;
    var wrapper = event.target.closest ? event.target.closest('[data-datefield]') : null;
    if (!wrapper) {
      return;
    }
    var parts = fieldParts(wrapper);
    if (key === 'Escape' && !parts.picker.hidden) {
      event.preventDefault();
      event.stopPropagation(); // Esc закрывает только сетку, а не слайдер или диалог под ней
      closePicker(wrapper, 'opener');
      return;
    }
    var button = event.target.closest('button[data-date]');
    var grid = shownGrid(wrapper);
    if (!button || !grid) {
      return;
    }
    if (key === 'Enter') {
      event.preventDefault();
      if (rangeKind(wrapper) === 'custom') {
        selectCustom(wrapper, button.getAttribute('data-date'), event.shiftKey, event.ctrlKey || event.metaKey);
      } else {
        choose(wrapper, button.getAttribute('data-date'));
      }
      return;
    }
    var date = parseIso(button.getAttribute('data-date'));
    var next = date ? target(date, key) : null;
    if (key === 'ArrowLeft' || key === 'ArrowRight' || key === 'ArrowUp' || key === 'ArrowDown' ||
        key === 'PageUp' || key === 'PageDown' || key === 'Home' || key === 'End') {
      event.preventDefault();
      if (next) {
        moveFocus(wrapper, grid, next);
      }
    }
  }, true);

  document.addEventListener('click', function (event) {
    var source = event.target.closest ? event.target : null;
    if (!source) {
      return;
    }
    var button = source.closest('button[data-date]');
    if (button) {
      var wrapper = button.closest('[data-datefield]');
      if (wrapper) {
        if (rangeKind(wrapper) === 'custom') {
          selectCustom(wrapper, button.getAttribute('data-date'), event.shiftKey, event.ctrlKey || event.metaKey);
        } else {
          choose(wrapper, button.getAttribute('data-date'));
        }
      }
      return;
    }
    // щелчок вне поля закрывает открытые сетки
    document.querySelectorAll('[data-datefield]').forEach(function (other) {
      var parts = fieldParts(other);
      if (parts.picker && !parts.picker.hidden && !other.contains(source)) {
        closePicker(other, null);
      }
    });
  });

  /* Запомнить, какой элемент управления сетки вызвал подмену, чтобы вернуть на него фокус. */
  document.addEventListener('htmx:beforeRequest', function (event) {
    var source = event.detail && event.detail.elt;
    pendingControl = null;
    if (!source || !source.hasAttribute) {
      return;
    }
    for (var i = 0; i < CONTROLS.length; i++) {
      if (source.hasAttribute(CONTROLS[i])) {
        pendingControl = CONTROLS[i];
        return;
      }
    }
  });

  /* Повторное нажатие «Выбрать дату» закрывает сетку, не делая запроса. */
  document.addEventListener('htmx:beforeRequest', function (event) {
    var source = event.detail && event.detail.elt;
    if (!source || !source.hasAttribute || !source.hasAttribute('data-datefield-open')) {
      return;
    }
    var wrapper = source.closest('[data-datefield]');
    if (wrapper && !fieldParts(wrapper).picker.hidden) {
      event.preventDefault();
      closePicker(wrapper, 'opener');
    }
  });

  /* Сетка пришла: показать, отметить выбранный день, поставить фокус. */
  document.addEventListener('htmx:afterSwap', function (event) {
    var swapped = (event.detail && event.detail.target) || event.target;
    if (!swapped || !swapped.hasAttribute || !swapped.hasAttribute('data-datefield-picker')) {
      return;
    }
    var wrapper = swapped.closest('[data-datefield]');
    var grid = wrapper && shownGrid(wrapper);
    if (!grid) {
      return;
    }
    var wasHidden = swapped.hidden;
    var control = pendingControl;
    pendingControl = null;
    openPicker(wrapper);
    markSelected(wrapper);
    if (control) {
      var same = grid.querySelector('[' + control + ']:not([disabled])');
      if (same) {
        same.focus();
      } else {
        focusInitial(grid);
      }
    } else if (pendingFocus) {
      var wanted = pendingFocus;
      pendingFocus = null;
      focusDay(grid, wanted);
    } else if (wasHidden) {
      focusInitial(grid);
    }
  });

  function normalizeRangeDisplay(wrapper) {
    var kind = rangeKind(wrapper);
    if (!kind) {
      return;
    }
    var parts = fieldParts(wrapper);
    if (!parts.input) {
      return;
    }
    var intervals = parseDateList(parts.input.value);
    if (!intervals.length) {
      return;
    }
    if (kind === 'custom') {
      parts.input.value = formatIntervals(intervals);
      return;
    }
    var first = parseText(intervals[0][0]);
    if (!first) {
      return;
    }
    if (kind === 'day') {
      parts.input.value = formatDay(intervals[0][0]);
      return;
    }
    var bounds = rangeBounds(kind, first);
    if (bounds) {
      parts.input.value = formatIntervals([[bounds.start, bounds.end]]);
    }
  }

  /* Смена вида периода или даты в форме отчёта обновляет подпись и подсветку без запроса. */
  document.addEventListener('change', function (event) {
    var field = event.target;
    if (!field || !field.hasAttribute || !field.hasAttribute('name')) {
      return;
    }
    var wrapper = field.closest ? field.closest('[data-datefield]') : null;
    if (wrapper && field.hasAttribute('data-datefield-input')) {
      normalizeRangeDisplay(wrapper);
      markSelected(wrapper);
      return;
    }
    var form = field.closest ? field.closest('form') : null;
    if (!form) {
      return;
    }
    form.querySelectorAll('[data-datefield-range]').forEach(function (item) {
      normalizeRangeDisplay(item);
      markSelected(item);
    });
  });

  /* Ввод с клавиатуры: маска ДД.ММ.ГГГГ; выбранный день в открытой сетке обновляется по значению поля. */
  document.addEventListener('input', function (event) {
    var field = event.target;
    if (!field.hasAttribute || !field.hasAttribute('data-datefield-input')) {
      return;
    }
    var type = event.inputType || '';
    var value = field.value;
    if (type.indexOf('insert') === 0 && !/^\d{4}-/.test(value) && !/[^\d.]/.test(value)) {
      var digits = value.replace(/\D/g, '').slice(0, 8);
      var masked = digits.slice(0, 2);
      if (digits.length > 2) {
        masked += '.' + digits.slice(2, 4);
      }
      if (digits.length > 4) {
        masked += '.' + digits.slice(4);
      }
      if (masked !== value) {
        field.value = masked;
      }
    }
    var wrapper = field.closest('[data-datefield]');
    if (wrapper) {
      markSelected(wrapper);
    }
  });
})();
