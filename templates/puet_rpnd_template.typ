// Шаблон РПНД ПУЕТ для Pandoc → Typst (CurInSync).
// Це pandoc-шаблон: змінні у знаках долара підставляються з метаданих, які готує
// scripts/render_pdf_source.py (шапка syllabus.md + дані паспорта ОП).
// Змінювати оформлення — лише за погодженням із Центром забезпечення якості освіти.

// Визначення, на які спирається вихід pandoc (сумісно з pandoc 3.1–3.6).
#let blockquote(body) = [
  #set text(size: 0.92em)
  #block(inset: (left: 1.2em, top: 0.3em, bottom: 0.3em), stroke: (left: 1.5pt + gray))[#body]
]
#let horizontalrule = line(start: (25%, 0%), end: (75%, 0%))
#let endnote(num, contents) = [
  #stack(dir: ltr, spacing: 3pt, super[#num], contents)
]

#let puet-blue = rgb("#1f3a68")

#set document(title: "$title$")
#set page(paper: "a4", margin: (top: 2cm, bottom: 2cm, left: 3cm, right: 1.5cm), numbering: "1", number-align: center)
#set text(font: ("Times New Roman", "Liberation Serif", "DejaVu Serif"), size: 12pt, lang: "uk")
#set par(justify: true, leading: 0.65em, first-line-indent: 1.25cm)
#set heading(numbering: none)
#show heading.where(level: 1): it => align(center, block(below: 1em, text(size: 14pt, weight: "bold", upper(it.body))))
#show heading.where(level: 2): it => block(above: 1.2em, below: 0.6em, text(size: 13pt, weight: "bold", it.body))
#show heading.where(level: 3): it => block(above: 1em, below: 0.5em, text(size: 12pt, weight: "bold", it.body))
#show heading.where(level: 4): it => block(above: 0.9em, below: 0.4em, text(size: 12pt, weight: "bold", style: "italic", it.body))
#show table: set text(size: 10.5pt)
#show table: set par(justify: false, first-line-indent: 0pt)
#set table(stroke: 0.5pt + black, inset: 4pt)
#show terms: it => {
  it.children.map(child => [
    #strong[#child.term]
    #block(inset: (left: 1.5em, top: -0.4em))[#child.description]
  ]).join()
}

// ------------------------------------------------------------------ титульна сторінка
#page(numbering: none)[
  #set par(first-line-indent: 0pt, justify: false)
  #align(center)[
    #text(weight: "bold")[$if(program.institution)$$program.institution$$else$Полтавський університет економіки і торгівлі$endif$]
  ]
  #v(1.5cm)
  #grid(columns: (1fr, 1fr), [],
    [
      *ЗАТВЕРДЖУЮ* \
      Заступник директора з навчальної роботи \
      \_\_\_\_\_\_\_\_\_\_\_\_\_\_\_\_\_\_ \
      «\_\_\_\_» \_\_\_\_\_\_\_\_\_\_\_\_ 20\_\_ р.
    ],
  )
  #v(3cm)
  #align(center)[
    #text(size: 16pt, weight: "bold")[$if(doc_kind)$$doc_kind$$else$РОБОЧА ПРОГРАМА$endif$] \
    #text(size: 13pt)[$if(doc_subtitle)$$doc_subtitle$$else$навчальної дисципліни$endif$] \
    #v(0.4cm)
    #text(size: 18pt, weight: "bold", fill: puet-blue)[«$title$»] \
    #v(0.4cm)
    $if(pdf_code)$($pdf_code$, $pdf_kind$)$endif$
  ]
  #v(1.5cm)
  #table(columns: (auto, 1fr), stroke: none, inset: 3pt,
    [Освітньо-професійний ступінь:], [$program.degree$],
    [Галузь знань:], [$program.field_of_study$],
    [Спеціальність:], [$program.specialty$],
    [Освітня програма:], [«$program.title$»],
    [Форма навчання:], [$program.study_form$],
  )
  #v(1fr)
  #align(center)[Полтава]
]

// ------------------------------------------------------------------ опис навчальної дисципліни
$if(course_id)$
#page[
  #set par(first-line-indent: 0pt)
  $if(authors)$
  *Укладачі:* $for(authors)$$authors$$sep$, $endfor$. \
  $endif$
  $if(instructors)$
  *Викладачі:* $for(instructors)$$instructors$$sep$, $endfor$.
  $endif$

  #v(0.5cm)
  #align(center, text(weight: "bold")[ОПИС НАВЧАЛЬНОЇ ДИСЦИПЛІНИ])
  #v(0.2cm)
  #table(columns: (1fr, 1.2fr),
    [Код освітнього компонента], [$pdf_code$],
    [Кількість кредитів ЄКТС], [$credits_ects$],
    [Загальна кількість годин], [$hours.total$],
    [Лекції, год], [$if(hours.lectures)$$hours.lectures$$else$—$endif$],
    [Практичні заняття, год], [$if(hours.practicals)$$hours.practicals$$else$—$endif$],
    [Семінарські заняття, год], [$if(hours.seminars)$$hours.seminars$$else$—$endif$],
    [Лабораторні заняття, год], [$if(hours.labs)$$hours.labs$$else$—$endif$],
    [Самостійна робота, год], [$if(hours.self_study)$$hours.self_study$$else$—$endif$],
    [Семестр], [$if(pdf_semester)$$pdf_semester$$else$—$endif$],
    [Форма підсумкового контролю], [$if(assessment)$$assessment$$else$—$endif$],
    [Пререквізити], [$if(pdf_prerequisites)$$pdf_prerequisites$$else$—$endif$],
    [Кореквізити], [$if(pdf_corequisites)$$pdf_corequisites$$else$—$endif$],
    [Компетентності], [$if(pdf_competencies)$$pdf_competencies$$else$—$endif$],
  )
  $if(pdf_prn)$
  #v(0.4cm)
  *Програмні результати навчання:*
  $for(pdf_prn)$
  #block(inset: (left: 0.8em), above: 0.4em)[• *$pdf_prn.code$.* $pdf_prn.text$]
  $endfor$
  $endif$
  $if(pdf_tech)$
  #v(0.4cm)
  *Технологічний профіль дисципліни:*
  #table(columns: (auto, auto, 1fr),
    [*Інструмент*], [*Версія*], [*Роль у курсі*],
    $for(pdf_tech)$
    [$pdf_tech.name$], [$pdf_tech.version$], [$pdf_tech.role$],
    $endfor$
  )
  $endif$
  $if(pdf_tech_list)$
  #v(0.4cm)
  *Технологічний профіль дисципліни:* $pdf_tech_list$.
  $endif$
  #v(1fr)
  #text(size: 9pt, fill: gray)[Документ згенеровано автоматично системою CurInSync з репозиторію освітньої програми. $if(git_commit)$Ревізія: $git_commit$.$endif$ $if(last_synced_with_industry)$Остання перевірка актуальності: $last_synced_with_industry$.$endif$]
]
$endif$

$body$
