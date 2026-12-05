import { useState, type ReactNode } from "react";
import { ClipboardList, Layers3, ShieldCheck } from "lucide-react";
import { Brand } from "./ui";

const features = [
  { tab: "МРТ", heading: "От исходного снимка до результатов обработки",
    detail: "Загрузите файл NIfTI и откройте срезы в трёх плоскостях. Когда обработка завершится, в карточке исследования появятся показатели и доступные для просмотра маски.",
    facts: [["Исходный снимок", "Аксиальные, корональные и сагиттальные срезы"], ["Результаты", "Объёмы структур, карты тканей и другие показатели по запущенным методам"]] },
  { tab: "Задания", heading: "Назначения и результаты когнитивных заданий",
    detail: "Психолог выбирает задания и при необходимости указывает срок. Перед началом клиент знакомится с инструкцией, а после выполнения может открыть результаты по назначению.",
    facts: [["Что можно пройти", "Простая реакция, Фланкер, цвет и слово, 2-back и переключение правил"], ["Что измеряется", "Точность, пропуски, время реакции и показатели по типам проб"]] },
  { tab: "Отчёты", heading: "Показатели и интерпретации в одном отчёте",
    detail: "Психолог выбирает материалы, добавляет свою интерпретацию и при необходимости прикрепляет нужные срезы. После публикации клиент может открыть отчёт и скачать его в PDF.",
    facts: [["Что входит", "Выбранные результаты МРТ и заданий, пояснения и снимки срезов"], ["Кто подготовил", "В опубликованном отчёте указаны данные психолога"]] },
] as const;

export function Landing({ children, theme }: { children: ReactNode; theme: ReactNode }) {
  const [feature, setFeature] = useState(0);
  const current = features[feature];
  return <main className="landing" id="start">
    <header className="landing-nav landing-width">
      <a href="#start" aria-label="НейроКонтур"><Brand /></a>
      <nav aria-label="Главная страница"><a href="#capabilities">Возможности</a><a href="#workflow">Как работает</a></nav>
      <div className="actions">{theme}<a className="button small" href="#account">Войти</a></div>
    </header>
    <section className="landing-hero landing-width" aria-labelledby="landing-title">
      <div className="landing-copy">
        <h1 id="landing-title">МРТ и когнитивные задания</h1>
        <p>Просматривайте исследования головного мозга, выполняйте назначения и получайте отчёты психолога.</p>
        <div className="actions wrap"><a className="button primary" href="#account">Открыть кабинет</a><a className="button" href="#capabilities">Посмотреть возможности</a></div>
      </div>
      <section id="capabilities" className="landing-stage" aria-label="Возможности платформы">
        <div className="landing-switch" role="group" aria-label="Выберите раздел">{features.map((item, index) =>
          <button type="button" key={item.tab} aria-controls="capability-description" aria-pressed={feature === index}
            onClick={() => setFeature(index)}>{item.tab}</button>)}</div>
        <div id="capability-description" className="landing-stage-info" aria-live="polite" aria-atomic="true">
          <h2>{current.heading}</h2><p>{current.detail}</p>
          <dl>{current.facts.map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}</dl>
        </div>
      </section>
    </section>
    <section id="workflow" className="landing-workflow"><div className="landing-width">
      <div><h2>От снимка до отчёта</h2><p>Показатели обработки и тестирования помогают специалисту оценивать результаты исследования.</p></div>
      <ol>
        <li><Layers3 size={21} /><div><strong>Загрузите исследование</strong><p>Откройте исходные срезы и сохранённые результаты обработки.</p></div></li>
        <li><ShieldCheck size={21} /><div><strong>Предоставьте доступ психологу</strong><p>Выберите, какие материалы доступны специалисту.</p></div></li>
        <li><ClipboardList size={21} /><div><strong>Получите отчёт</strong><p>Психолог добавляет интерпретации и при необходимости прикрепляет нужные срезы.</p></div></li>
      </ol>
    </div></section>
    <section id="account" className="landing-width landing-account">{children}</section>
    <footer className="landing-footer landing-width"><a href="#start"><Brand /></a><a href="#account">Войти в кабинет</a></footer>
  </main>;
}
