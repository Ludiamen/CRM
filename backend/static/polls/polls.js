// Динамические вопросы и варианты формы опроса (SPEC-029, FR-1135): внешний файл, без inline-кода.
(function () {
  "use strict";
  const form = document.querySelector("[data-poll-form]");
  if (!form) return;
  const questions = form.querySelector("[data-questions]");
  const questionTemplate = document.querySelector("[data-question-template]");
  const optionTemplate = document.querySelector("[data-option-template]");

  function fill(template, index) {
    return template.innerHTML.replaceAll("__q__", String(index));
  }

  function addOption(question) {
    const index = question.dataset.index;
    const holder = question.querySelector("[data-options]");
    holder.insertAdjacentHTML("beforeend", fill(optionTemplate, index));
  }

  function addQuestion() {
    const used = Array.from(questions.querySelectorAll("[data-question]"))
      .map((item) => Number(item.dataset.index) + 1);
    const index = used.length ? Math.max(...used) : 0;
    questions.insertAdjacentHTML("beforeend", fill(questionTemplate, index));
    const added = questions.querySelector(`[data-question][data-index="${index}"]`);
    addOption(added);
    addOption(added);
    added.querySelector("input[name$='_text']")?.focus();
  }

  document.querySelector("[data-add-question]")?.addEventListener("click", addQuestion);
  form.addEventListener("click", function (event) {
    const add = event.target.closest("[data-add-option]");
    if (add) {
      event.preventDefault();
      addOption(add.closest("[data-question]"));
      return;
    }
    const remove = event.target.closest("[data-remove-option]");
    if (remove) {
      event.preventDefault();
      const group = remove.closest("[data-option]");
      const all = group.parentElement.querySelectorAll("[data-option]");
      if (all.length > 2) group.remove();
    }
  });
})();