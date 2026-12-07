// Finance leadership deck for the CFO AI agent POC, in the web app's light theme (web/index.html :root).
const pptxgen = require("pptxgenjs");
const React = require("react");
const ReactDOMServer = require("react-dom/server");
const sharp = require("sharp");
const fa = require("react-icons/fa6");
const path = require("path");
// Usage: npm i pptxgenjs react react-dom react-icons sharp && node docs/deck/build.js [out.pptx]
// Optional: set PPTX_SKILL to a folder containing scripts/apply_theme.js to write the colour theme into the file.
let applyTheme = async () => {};
try { if (process.env.PPTX_SKILL) ({ applyTheme } = require(process.env.PPTX_SKILL + "/scripts/apply_theme.js")); } catch { /* theme step is optional */ }

const IMG = path.join(__dirname, "img");
const OUT = process.argv[2] || path.join(__dirname, "..", "CFO_AI_Agent_Leadership_Briefing.pptx");

// Same tokens as the app: neutral canvas, white cards, ONE blue accent, soft green / red for good / bad.
const THEME = {
  name: "CFO Intelligence Light",
  headFontFace: "Cambria",
  bodyFontFace: "Calibri",
  colors: {
    dk1: "16181D", lt1: "FFFFFF", dk2: "3B3F48", lt2: "F6F7F9",
    accent1: "4361EE", accent2: "0E9F6E", accent3: "E5484D", accent4: "8B7CF6", accent5: "6B7180", accent6: "C27803",
    hlink: "4361EE", folHlink: "3048D4",
  },
};
const HEX = { line: "E7E8EC", line2: "DCDFE5", muted: "6B7180", dim: "9AA0AD", tint: "EEF1FF", tint2: "F4F1FF", blueL: "C9D2FD", goodbg: "E6F6EF", badbg: "FDECED", amberbg: "FFF6E5", track: "ECEEF3", ink: "16181D" };
const ICOL = { blue: "#4361EE", green: "#0E9F6E", red: "#E5484D", violet: "#8B7CF6", muted: "#6B7180", amber: "#C27803" };
const BGS = { blue: HEX.tint, green: HEX.goodbg, red: HEX.badbg, violet: HEX.tint2, muted: HEX.track, amber: HEX.amberbg };

async function icon(Comp, color, size = 256) {
  const svg = ReactDOMServer.renderToStaticMarkup(React.createElement(Comp, { color, size: String(size) }));
  const buf = await sharp(Buffer.from(svg)).png().toBuffer();
  return "image/png;base64," + buf.toString("base64");
}

(async () => {
  const pres = new pptxgen();
  pres.layout = "LAYOUT_WIDE"; // 13.33 x 7.5
  pres.title = "CFO AI Agent: story-style video briefings and an AI finance assistant";
  pres.author = "Finance Systems";
  pres.subject = "Proof of concept briefing for Finance leadership";
  pres.theme = { headFontFace: THEME.headFontFace, bodyFontFace: THEME.bodyFontFace };
  const C = pres.SchemeColor;

  // ---------- layouts ----------
  pres.defineSlideMaster({
    title: "TITLE",
    background: { color: C.background2 },
    objects: [
      { placeholder: { options: { name: "kicker", type: "body", x: 0.7, y: 1.45, w: 5.9, h: 0.4, fontSize: 12, bold: true, color: C.accent1, charSpacing: 3, margin: 0 }, text: "" } },
      { placeholder: { options: { name: "title", type: "title", x: 0.7, y: 1.9, w: 5.9, h: 2.25, fontSize: 42, bold: true, color: C.text1, valign: "top", align: "left", margin: 0 }, text: "" } },
      { placeholder: { options: { name: "body", type: "body", x: 0.7, y: 4.3, w: 5.6, h: 1.4, fontSize: 17, color: C.text2, valign: "top", align: "left", margin: 0 }, text: "" } },
    ],
  });
  pres.defineSlideMaster({
    title: "CONTENT",
    background: { color: C.background2 },
    margin: [0.5, 0.6, 0.6, 0.6],
    objects: [
      { rect: { x: 0.6, y: 0.42, w: 0.07, h: 0.24, fill: { color: C.accent1 }, line: { type: "none" } } },
      { placeholder: { options: { name: "kicker", type: "body", x: 0.78, y: 0.39, w: 11.5, h: 0.3, fontSize: 11, bold: true, color: C.accent1, charSpacing: 3, margin: 0 }, text: "" } },
      { placeholder: { options: { name: "title", type: "title", x: 0.6, y: 0.74, w: 12.1, h: 0.8, fontSize: 32, bold: true, color: C.text1, valign: "top", align: "left", margin: 0 }, text: "" } },
      { text: { text: "CFO Intelligence  ·  Proof of concept  ·  synthetic demo data", options: { x: 0.6, y: 7.05, w: 8, h: 0.25, fontSize: 10, color: C.accent5, margin: 0 } } },
    ],
    slideNumber: { x: 12.3, y: 7.05, w: 0.45, h: 0.25, fontSize: 10, color: "9AA0AD", align: "right" },
  });

  const KEYS = { video: fa.FaCirclePlay, chat: fa.FaComments, pen: fa.FaPenToSquare, shield: fa.FaShieldHalved, calc: fa.FaCalculator,
    lock: fa.FaLock, flask: fa.FaListCheck, db: fa.FaDatabase, gear: fa.FaGears, users: fa.FaUserTie, qb: fa.FaFileInvoiceDollar,
    flag: fa.FaTriangleExclamation, plug: fa.FaPlug, wrench: fa.FaScrewdriverWrench, rocket: fa.FaRocket, chart: fa.FaChartLine,
    mail: fa.FaEnvelopeOpenText, key: fa.FaKey, sitemap: fa.FaSitemap, check: fa.FaCheck };
  const I = {};
  for (const [tone, hex] of Object.entries(ICOL)) { I[tone] = {}; for (const [k, comp] of Object.entries(KEYS)) I[tone][k] = await icon(comp, hex); }

  const T = (s, text, o) => s.addText(text, { isTextBox: true, margin: 0, color: C.text1, fontSize: 14, valign: "top", ...o });
  const card = (s, x, y, w, h, name, fill = C.background1) =>
    s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x, y, w, h, rectRadius: 0.14, fill: { color: fill }, line: { color: HEX.line, width: 0.75 },
      shadow: { type: "outer", color: HEX.ink, opacity: 0.06, blur: 10, offset: 2, angle: 90 }, objectName: name });
  // icon in a soft tinted circle (the app's chip style); tone = blue | green | red | violet | muted | amber
  const dot = (s, x, y, d, tone, key, name) => {
    s.addShape(pres.shapes.OVAL, { x, y, w: d, h: d, fill: { color: BGS[tone] }, line: { type: "none" }, objectName: name + " circle" });
    const p = d * 0.27;
    s.addImage({ data: I[tone][key], x: x + p, y: y + p, w: d - 2 * p, h: d - 2 * p, objectName: name + " icon", altText: name });
  };
  const pill = (s, x, y, w, h, text, tone, name, o = {}, fill = BGS[tone]) => {
    s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x, y, w, h, rectRadius: h / 2, fill: { color: fill }, line: fill === "FFFFFF" ? { color: HEX.line, width: 0.75 } : { type: "none" }, objectName: name });
    T(s, text, { x, y, w, h, fontSize: 11, bold: true, align: "center", valign: "middle", color: ICOL[tone].slice(1), ...o });
  };
  const content = (sectionTitle, kicker, title) => {
    const s = pres.addSlide({ masterName: "CONTENT", sectionTitle });
    s.addText(kicker, { placeholder: "kicker" });
    s.addText(title, { placeholder: "title" });
    return s;
  };
  const framedImage = (s, file, x, y, w, h, name, pad = 0.06) => {
    s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x: x - pad, y: y - pad, w: w + 2 * pad, h: h + 2 * pad, rectRadius: 0.1, fill: { color: C.background1 }, line: { color: HEX.line, width: 0.75 },
      shadow: { type: "outer", color: HEX.ink, opacity: 0.1, blur: 16, offset: 4, angle: 90 }, objectName: name + " frame" });
    s.addImage({ path: path.join(IMG, file), x, y, w, h, objectName: name, altText: name });
  };
  const arrow = (s, x, y, w, h, name) => s.addShape(pres.shapes.LINE, { x, y, w, h, line: { color: HEX.dim, width: 1.5, endArrowType: "triangle" }, objectName: name });

  // ---------- 1. Title ----------
  pres.addSection({ title: "Introduction" });
  let s = pres.addSlide({ masterName: "TITLE", sectionTitle: "Introduction" });
  s.addText("CFO INTELLIGENCE  ·  PROOF OF CONCEPT", { placeholder: "kicker" });
  s.addText("From dashboards to briefings you can watch and ask", { placeholder: "title" });
  s.addText("An AI agent that explains what moved, what drove it and what still needs a reason: as a short story-style video, and an assistant that answers in your language", { placeholder: "body" });
  s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x: 6.85, y: 0.85, w: 6.0, h: 5.8, rectRadius: 0.3, fill: { color: HEX.tint }, line: { type: "none" }, objectName: "Hero tint panel" });
  framedImage(s, "app_hero.png", 7.15, 1.75, 5.4, 3.375, "Screenshot of the CFO Intelligence app: video briefing and AI assistant");
  pill(s, 7.15, 5.5, 1.9, 0.4, "Story-style video", "blue", "Tag video", {}, "FFFFFF");
  pill(s, 9.2, 5.5, 1.5, 0.4, "AI assistant", "violet", "Tag assistant", {}, "FFFFFF");
  pill(s, 10.85, 5.5, 1.7, 0.4, "4 languages", "green", "Tag languages", {}, "FFFFFF");
  T(s, "December 2026  ·  live demo: prakhar267.github.io/cfo-ai-video-agent", { x: 0.7, y: 6.55, w: 6, h: 0.3, fontSize: 12, color: C.accent5 });
  s.addNotes("Purpose: show leadership a working proof of concept and agree a pilot. Everything runs on synthetic data shaped exactly like our QuickBooks ledger, so we can demo freely; switching to live data is a one-file change. The live demo link works on any laptop or phone.");

  // ---------- 2. Where we are ----------
  s = content("Introduction", "WHERE WE ARE", "We automated the data. Next, we automate the story");
  const steps = [
    ["QuickBooks to GCP", "API extraction already loads every company's ledger into our GCP database", "Done", "muted", "qb"],
    ["Dynamic dashboards", "Transformations and dashboards replaced the Excel pack; no manual work", "Done", "muted", "chart"],
    ["Briefings and assistant", "An AI agent turns the same data into story-style videos and answers questions", "This POC", "blue", "video"],
  ];
  steps.forEach(([h, d, tag, tone, ic], i) => {
    const x = 0.6 + i * 4.15;
    card(s, x, 1.85, 3.85, 2.75, `Step ${i + 1} card`);
    dot(s, x + 0.3, 2.15, 0.7, tone, ic, `Step ${i + 1}`);
    pill(s, x + 2.5, 2.3, 1.05, 0.38, tag, tone === "blue" ? "blue" : "green", `Step ${i + 1} status`);
    T(s, h, { x: x + 0.3, y: 3.05, w: 3.3, h: 0.45, fontSize: 20, bold: true, fontFace: THEME.headFontFace });
    T(s, d, { x: x + 0.3, y: 3.55, w: 3.3, h: 0.95, fontSize: 14, color: C.text2 });
    if (i < 2) arrow(s, x + 3.88, 3.22, 0.24, 0, `Arrow ${i + 1}`);
  });
  [["~40%", "efficiency already delivered by automating the pack"], ["8.5 yrs", "of monthly history the agent uses for context"], ["0", "manual steps from ledger to video briefing"]].forEach(([n, l], i) => {
    const x = 0.6 + i * 4.15;
    T(s, n, { x, y: 5.0, w: 3.85, h: 0.95, fontSize: 54, bold: true, color: i === 0 ? C.accent1 : C.text1, fontFace: THEME.headFontFace });
    T(s, l, { x, y: 5.95, w: 3.6, h: 0.6, fontSize: 14, color: C.accent5 });
  });
  s.addNotes("The heavy lifting is done: data extraction and dashboards already save about 40% of effort. The gap is interpretation: someone still has to read the dashboard and explain the movements. That is what this agent does.");

  // ---------- 3. What leadership gets ----------
  pres.addSection({ title: "What it does" });
  s = content("What it does", "WHAT LEADERSHIP GETS", "A briefing to watch, an assistant to ask, a record of the why");
  framedImage(s, "app_hero.png", 0.66, 1.9, 6.6, 4.125, "Screenshot: the video briefing and the AI assistant side by side");
  T(s, "The video and the assistant sit side by side at the top; the numbers follow below", { x: 0.6, y: 6.25, w: 6.7, h: 0.35, fontSize: 12, italic: true, color: C.accent5 });
  const gets = [
    ["video", "blue", "A story-style video briefing", "About 3 minutes: a hook, the page-4 numbers chapter by chapter, the twist and three takeaways."],
    ["chat", "violet", "An AI assistant on call", "Ask a follow-up about the video, or anything else. English, Hindi, Punjabi or Bengali, typed or spoken."],
    ["pen", "green", "A register of the why", "Unusual moves are flagged. One line from management is reused in every later video and answer."],
  ];
  gets.forEach(([ic, tone, h, d], i) => {
    const y = 1.85 + i * 1.62;
    card(s, 7.7, y, 5.0, 1.42, `Benefit ${i + 1} card`);
    dot(s, 7.95, y + 0.33, 0.75, tone, ic, `Benefit ${i + 1}`);
    T(s, h, { x: 8.95, y: y + 0.2, w: 3.6, h: 0.4, fontSize: 17, bold: true });
    T(s, d, { x: 8.95, y: y + 0.6, w: 3.6, h: 0.75, fontSize: 12.5, color: C.text2 });
  });
  s.addNotes("Leadership feedback shaped this screen: highlight the video and the AI assistant, keep it light and non-technical. Scope stays narrow on purpose: revenue, cost of sales, overheads, receivables and what drove them.");

  // ---------- 4. The video briefing ----------
  s = content("What it does", "DEMO 1  ·  THE VIDEO BRIEFING", "Told like a story, not read like a report");
  framedImage(s, "v_hook.png", 0.66, 1.9, 7.6, 4.275, "Video still: the opening hook, revenue up 14.7% but profit up 11.0%");
  T(s, "It opens with a question: revenue grew 14.7%, so did profit? Not quite. Then it shows where the money went.", { x: 0.6, y: 6.35, w: 7.8, h: 0.5, fontSize: 12.5, italic: true, color: C.accent5 });
  card(s, 8.7, 1.84, 4.0, 4.96, "Chapter list card");
  T(s, "THE STORY, CHAPTER BY CHAPTER", { x: 9.0, y: 2.05, w: 3.5, h: 0.3, fontSize: 10.5, bold: true, color: C.accent1, charSpacing: 2 });
  const chapters = [["The big question", "hook"], ["The scorecard", "page 4"], ["Month by month", "page 4"], ["Where the money went", "page 4"], ["The cost of delivering", "page 4"],
    ["Money owed to you", "page 4"], ["Who pays the bills", "page 4"], ["The twist", "insight"], ["Three things to remember", "recap"], ["Your next step", "ask why"]];
  chapters.forEach(([c, tag], i) => {
    const y = 2.47 + i * 0.42;
    T(s, String(i + 1), { x: 9.0, y, w: 0.3, h: 0.32, fontSize: 12, bold: true, color: C.accent1, valign: "middle" });
    T(s, c, { x: 9.35, y, w: 2.3, h: 0.32, fontSize: 13, valign: "middle" });
    T(s, tag, { x: 11.55, y, w: 0.95, h: 0.32, fontSize: 10.5, color: tag === "page 4" ? C.accent2 : C.accent5, align: "right", valign: "middle" });
  });
  s.addNotes("Play a sample from the live demo. The style borrows storytelling techniques from good YouTube explainers: a cold-open question, chapter cards, big on-screen keywords, a twist, a recap and a call to action. Every figure still comes from the engine, never from the AI.");

  // ---------- 5. Page 4 covered ----------
  s = content("What it does", "WHAT THE VIDEO COVERS", "Every section of dashboard page 4, explained");
  const tiles = [["v_scorecard.png", "KPI cards", "profit, margins, receivables, DSO"], ["v_months.png", "Monthly P&L chart", "income, overheads, net profit"],
    ["v_opex.png", "Overheads by account", "share of revenue, biggest change"], ["v_cos.png", "Cost of sales", "by account, share of revenue"],
    ["v_receivables.png", "Aged receivables", "age bands, overdue, top debtors"], ["v_customers.png", "Top 5 customers", "share of revenue, open balances"]];
  tiles.forEach(([f, h, d], i) => {
    const x = 0.72 + (i % 3) * 4.05, y = 1.85 + Math.floor(i / 3) * 2.6, w = 3.6, ih = w * 9 / 16;
    framedImage(s, f, x, y, w, ih, `Video still: ${h}`, 0.05);
    T(s, h, { x, y: y + ih + 0.13, w: 1.7, h: 0.3, fontSize: 13, bold: true });
    T(s, d, { x: x + 1.6, y: y + ih + 0.14, w: 2.0, h: 0.3, fontSize: 10, color: C.accent5, align: "right" });
  });
  s.addNotes("Leadership asked for page 4 of the existing dashboard (Company detail, chart view) to be covered in detail. The video walks through it in the same order as the page, so anyone who knows the dashboard can follow it. Receivables in the demo are synthetic.");

  // ---------- 6. Your points + languages ----------
  s = content("What it does", "DEMO 2  ·  THE AI ASSISTANT", "Make a video from your own points, in your language");
  card(s, 0.6, 1.85, 7.6, 4.95, "Custom video card");
  T(s, "TYPE A BRIEF AND BULLET POINTS IN CHAT", { x: 0.9, y: 2.05, w: 7, h: 0.3, fontSize: 10.5, bold: true, color: C.accent1, charSpacing: 2 });
  framedImage(s, "v_custom_points.png", 0.95, 2.55, 3.3, 1.856, "Video still: Board update on Q1 with four talking points", 0.04);
  arrow(s, 4.35, 3.48, 0.35, 0, "Points to chapter arrow");
  framedImage(s, "v_custom_check.png", 4.8, 2.55, 3.1, 1.744, "Video still: the advisory claim checked against the accounts", 0.04);
  T(s, "1. Your points become the chapters", { x: 0.95, y: 4.6, w: 3.3, h: 0.3, fontSize: 13, bold: true });
  T(s, "one chapter per point, in your order, with the real figures behind it", { x: 0.95, y: 4.92, w: 3.3, h: 0.6, fontSize: 11.5, color: C.text2 });
  T(s, "2. Every claim is checked", { x: 4.8, y: 4.6, w: 3.2, h: 0.3, fontSize: 13, bold: true });
  T(s, "\"Growth came from new advisory clients\": the accounts show Advisory fell $144.1K; growth came from Tax Returns", { x: 4.8, y: 4.92, w: 3.2, h: 0.85, fontSize: 11.5, color: C.text2 });
  T(s, "Points with no matching figures (\"thank the team\") become a message card in your own words", { x: 0.95, y: 6.0, w: 7.0, h: 0.6, fontSize: 11.5, italic: true, color: C.accent5 });
  framedImage(s, "chat_hindi.png", 8.85, 1.88, 2.95, 4.479, "Screenshot: the assistant answering in Hindi", 0.05);
  const langs = [["EN", "blue"], ["हिन्दी", "violet"], ["ਪੰਜਾਬੀ", "green"], ["বাংলা", "amber"]];
  langs.forEach(([l, tone], i) => pill(s, 12.0, 2.1 + i * 0.62, 0.8, 0.42, l, tone, `Language ${i + 1}`, { fontSize: 12 }));
  T(s, "typed or spoken", { x: 11.95, y: 4.65, w: 0.95, h: 0.6, fontSize: 10.5, color: C.accent5, align: "center" });
  s.addNotes("Two things leadership asked for. First: describe the story you want and the agent builds the video, checking each claim against the accounts and correcting it politely when the numbers disagree. Second: chat in English, Hindi, Punjabi or Bengali, with the same figures in every language.");

  // ---------- 7. Drill-down ----------
  pres.addSection({ title: "How it thinks" });
  s = content("How it thinks", "DRILL-DOWN EXAMPLE  ·  Q1 FY2027 VS Q4 FY2026", "Overheads rose $200.5K. The agent shows where");
  card(s, 0.6, 1.85, 6.9, 4.95, "Overheads chart card");
  T(s, "CHANGE IN OVERHEADS BY DRIVER", { x: 0.9, y: 2.1, w: 6.3, h: 0.3, fontSize: 10.5, bold: true, color: C.accent5, charSpacing: 2 });
  const ovh = [["Employee Costs", 131.5], ["Marketing", 28.2], ["Professional Fees", 12.5], ["Technology & Software", 11.7], ["Other Overheads", 11.5], ["Travel", 2.6]];
  ovh.forEach(([n, v], i) => {
    const y = 2.55 + i * 0.6, maxW = 2.9, w = Math.max(0.08, v / 131.5 * maxW);
    T(s, n, { x: 0.9, y, w: 2.3, h: 0.42, fontSize: 14, color: C.text2, valign: "middle" });
    s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x: 3.3, y: y + 0.07, w: maxW, h: 0.28, rectRadius: 0.14, fill: { color: HEX.track }, line: { type: "none" }, objectName: n + " track" });
    s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x: 3.3, y: y + 0.07, w, h: 0.28, rectRadius: 0.14, fill: { color: i === 0 ? "E5484D" : "F4A3A6" }, line: { type: "none" }, objectName: n + " bar" });
    T(s, "+$" + v.toFixed(1) + "K", { x: 6.3, y, w: 1.0, h: 0.42, fontSize: 14, bold: true, align: "right", valign: "middle", color: i === 0 ? C.accent3 : C.text1 });
  });
  T(s, "Total +$200.5K (+18.5%) vs Q4 FY2026", { x: 0.9, y: 6.3, w: 6.3, h: 0.3, fontSize: 12, italic: true, color: C.accent5 });
  const drill = [["Employee Costs", "+$131.5K", "65.6% of the rise  ·  1.7 pts off net margin"], ["Wages and salaries", "+$116.7K", "the account inside Employee Costs"], ["Company A", "+$73.9K", "the company behind most of the increase"]];
  drill.forEach(([h, n, d], i) => {
    const y = 1.85 + i * 1.72;
    card(s, 7.85, y, 4.85, 1.38, `Drill level ${i + 1}`);
    s.addShape(pres.shapes.OVAL, { x: 8.1, y: y + 0.46, w: 0.46, h: 0.46, fill: { color: HEX.tint }, line: { type: "none" }, objectName: `Drill level ${i + 1} marker` });
    T(s, String(i + 1), { x: 8.1, y: y + 0.46, w: 0.46, h: 0.46, fontSize: 14, bold: true, align: "center", valign: "middle", color: C.accent1 });
    T(s, h, { x: 8.8, y: y + 0.2, w: 2.4, h: 0.4, fontSize: 17, bold: true });
    T(s, n, { x: 10.9, y: y + 0.2, w: 1.6, h: 0.4, fontSize: 17, bold: true, align: "right", color: C.accent3 });
    T(s, d, { x: 8.8, y: y + 0.68, w: 3.7, h: 0.5, fontSize: 13, color: C.text2 });
    if (i < 2) arrow(s, 8.33, y + 1.4, 0, 0.32, `Drill arrow ${i + 1}`);
  });
  s.addNotes("A real answer from the POC. Ask 'why did overheads rise last quarter?' and the agent breaks the movement down, then drills into the biggest driver by account and by company. Every layer reconciles to the layer above, to the cent.");

  // ---------- 8. What vs why ----------
  s = content("How it thinks", "WHAT VS WHY", "The data shows what moved. Management supplies why");
  const flags = [["Marketing", "+58.5%", "+$28.2K  ·  usually +8.2% at this time of year", "Very unusual"], ["Employee Costs", "+17.3%", "+$131.5K  ·  usually +5.6% at this time of year", "Unusual"]];
  T(s, "FLAGGED AUTOMATICALLY IN Q1 FY2027", { x: 0.6, y: 1.9, w: 6, h: 0.3, fontSize: 10.5, bold: true, color: C.accent6, charSpacing: 2 });
  flags.forEach(([g, p, d, z], i) => {
    const y = 2.35 + i * 1.6;
    card(s, 0.6, y, 5.9, 1.36, `Flag ${i + 1} card`);
    dot(s, 0.85, y + 0.33, 0.7, "amber", "flag", `Flag ${i + 1}`);
    T(s, [{ text: g + "  ", options: { bold: true } }, { text: p, options: { bold: true, color: C.accent3 } }], { x: 1.8, y: y + 0.25, w: 3.2, h: 0.45, fontSize: 19 });
    T(s, d, { x: 1.8, y: y + 0.74, w: 4.5, h: 0.4, fontSize: 12.5, color: C.text2 });
    pill(s, 4.95, y + 0.27, 1.35, 0.36, z, "amber", `Flag ${i + 1} tag`, { fontSize: 10.5 });
  });
  T(s, "Compared with the same period in each of the last 7 years. Only material movements (at least 0.4% of revenue) are flagged, so yearly patterns such as November software renewals are not.", { x: 0.6, y: 5.7, w: 5.9, h: 0.9, fontSize: 12, color: C.accent5, italic: true });
  const loop = [["The agent flags it", "and asks management to confirm the driver; it never guesses a reason"], ["Finance adds one line", "e.g. \"Brand campaign for Company B approved in July\""], ["Every later report uses it", "the video and the assistant quote the reason"]];
  loop.forEach(([h, d], i) => {
    const y = 1.9 + i * 1.55;
    card(s, 7.0, y, 5.7, 1.3, `Loop step ${i + 1}`);
    T(s, String(i + 1), { x: 7.25, y: y + 0.22, w: 0.6, h: 0.8, fontSize: 40, bold: true, color: C.accent1, fontFace: THEME.headFontFace });
    T(s, h, { x: 8.0, y: y + 0.22, w: 4.5, h: 0.4, fontSize: 17, bold: true });
    T(s, d, { x: 8.0, y: y + 0.65, w: 4.5, h: 0.55, fontSize: 13, color: C.text2 });
  });
  T(s, "This builds the business context that forecasting will need", { x: 7.0, y: 6.55, w: 5.7, h: 0.35, fontSize: 13, color: C.accent1, italic: true });
  s.addNotes("Eight years of data tell us what went wrong, but not why; that context was never recorded. The agent flags what is unusual against history and asks. Both flags here are events seeded in the test data: a marketing campaign and new hires.");

  // ---------- 9. Controls ----------
  s = content("How it thinks", "CONTROLS", "Numbers you can sign off");
  const ctrls = [["calc", "blue", "Deterministic engine", "All maths runs in plain, auditable code. Same input, same answer, every time."],
    ["lock", "violet", "AI never calculates", "The model only words the result and picks which analysis to run; it cannot invent a figure."],
    ["shield", "green", "Numbers guardrail", "Any AI-written sentence with a figure not in the computed facts is rejected. Your own claims are checked too."],
    ["flask", "amber", "Reconciled and tested", "52 automated tests: drivers sum to totals, companies sum to group, every language gives the same figures."]];
  ctrls.forEach(([ic, tone, h, d], i) => {
    const x = 0.6 + (i % 2) * 6.15, y = 1.9 + Math.floor(i / 2) * 2.45;
    card(s, x, y, 5.95, 2.2, `Control ${i + 1} card`);
    dot(s, x + 0.35, y + 0.4, 0.85, tone, ic, `Control ${i + 1}`);
    T(s, h, { x: x + 1.5, y: y + 0.38, w: 4.2, h: 0.45, fontSize: 20, bold: true, fontFace: THEME.headFontFace });
    T(s, d, { x: x + 1.5, y: y + 0.9, w: 4.2, h: 1.1, fontSize: 14, color: C.text2 });
  });
  s.addNotes("For the controllers. AI handles language, never arithmetic. In production we add an audit log of every question and every analysis run.");

  // ---------- 10. Architecture ----------
  pres.addSection({ title: "How it is built" });
  s = content("How it is built", "ARCHITECTURE", "It sits on top of what we already run");
  const boxes = [["qb", "QuickBooks Online", "source ledgers", "Existing", 0.6], ["db", "GCP database", "existing pipeline", "Existing", 3.05], ["gear", "KPI and variance engine", "drivers, history, anomalies", "New", 5.5]];
  boxes.forEach(([ic, h, d, tag, x]) => {
    card(s, x, 2.55, 2.15, 2.1, h + " box");
    dot(s, x + 0.72, 2.75, 0.7, tag === "New" ? "blue" : "muted", ic, h);
    T(s, h, { x: x + 0.15, y: 3.55, w: 1.85, h: 0.6, fontSize: 14, bold: true, align: "center" });
    T(s, d, { x: x + 0.15, y: 4.12, w: 1.85, h: 0.4, fontSize: 12, color: C.text2, align: "center" });
    T(s, tag.toUpperCase(), { x, y: 2.2, w: 2.15, h: 0.3, fontSize: 10, bold: true, align: "center", charSpacing: 3, color: tag === "New" ? C.accent1 : C.accent5 });
  });
  [2.78, 5.23].forEach((x, i) => arrow(s, x, 3.6, 0.24, 0, `Flow arrow ${i + 1}`));
  const agents = [["video", "Video briefing agent", "story script, slides, voice, MP4", 1.95, "blue"], ["chat", "AI assistant", "4 languages, read-only tools", 3.85, "violet"]];
  agents.forEach(([ic, h, d, y, tone]) => {
    card(s, 8.15, y, 2.45, 1.55, h + " box");
    dot(s, 8.35, y + 0.42, 0.7, tone, ic, h);
    T(s, h, { x: 9.15, y: y + 0.33, w: 1.35, h: 0.6, fontSize: 13, bold: true });
    T(s, d, { x: 9.15, y: y + 0.92, w: 1.35, h: 0.5, fontSize: 11, color: C.text2 });
  });
  arrow(s, 7.68, 3.6, 0.45, -0.9, "Flow to video");
  arrow(s, 7.68, 3.6, 0.45, 1.0, "Flow to assistant");
  card(s, 11.05, 2.55, 1.65, 2.1, "Leadership box");
  dot(s, 11.53, 2.75, 0.7, "green", "users", "Finance leadership");
  T(s, "Finance leadership", { x: 11.1, y: 3.55, w: 1.55, h: 0.6, fontSize: 13, bold: true, align: "center" });
  T(s, "email · Teams · web", { x: 11.1, y: 4.12, w: 1.55, h: 0.4, fontSize: 11, color: C.text2, align: "center" });
  [[10.62, 2.72, 0.4, 0.6], [10.62, 4.62, 0.4, -0.75]].forEach(([x, y, w, h], i) => arrow(s, x, y, w, h, `Flow to leadership ${i + 1}`));
  const tags = ["Claude on Vertex AI", "Google Text-to-Speech", "Cloud Run", "Cloud Scheduler", "Cloud Storage", "SSO via IAP"];
  T(s, "PRODUCTION ON OUR GCP ESTATE", { x: 0.6, y: 5.45, w: 6, h: 0.3, fontSize: 10.5, bold: true, color: C.accent1, charSpacing: 2 });
  tags.forEach((t, i) => {
    const x = 0.6 + i * 2.03;
    s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x, y: 5.85, w: 1.88, h: 0.46, rectRadius: 0.23, fill: { color: C.background1 }, line: { color: HEX.line, width: 0.75 }, objectName: t + " tag" });
    T(s, t, { x, y: 5.85, w: 1.88, h: 0.46, fontSize: 12, align: "center", valign: "middle", color: C.text2 });
  });
  s.addNotes("Nothing upstream changes. The new engine reads the existing database through a read-only account. Claude runs on Vertex AI inside our Google Cloud project, so data stays in our estate. Today's demo runs on GitHub Pages with the engine hosted on Vercel.");

  // ---------- 11. Results ----------
  s = content("How it is built", "POC RESULTS", "Built, tested, and shaped by leadership feedback");
  const stats = [["~3 min", "story-style briefing covering page 4", "blue"], ["~1 min", "to render a briefing on a laptop", "violet"], ["4", "chat languages, typed or spoken", "green"], ["100%", "of figures traceable to the ledger", "amber"]];
  stats.forEach(([n, l, tone], i) => {
    const x = 0.6 + i * 3.1;
    card(s, x, 1.9, 2.9, 2.2, `Stat ${i + 1}`);
    T(s, n, { x: x + 0.3, y: 2.15, w: 2.4, h: 0.95, fontSize: 46, bold: true, color: ICOL[tone].slice(1), fontFace: THEME.headFontFace });
    T(s, l, { x: x + 0.3, y: 3.2, w: 2.35, h: 0.75, fontSize: 13.5, color: C.text2 });
  });
  T(s, "LEADERSHIP FEEDBACK, ACTED ON", { x: 0.6, y: 4.45, w: 6, h: 0.3, fontSize: 10.5, bold: true, color: C.accent1, charSpacing: 2 });
  const done = [["Highlight the video and the AI assistant", "side by side at the top"], ["Summarise dashboard page 4", "every section, in page order"], ["Explain it like a story", "hook, twist, three takeaways"],
    ["Follow-up questions on the video", "one click under each briefing"], ["Regional languages in chat", "Hindi, Punjabi, Bengali"], ["Make a video from my points", "claims checked against the accounts"],
    ["Light colours, non-technical", "matches the existing dashboard"], ["Works on a phone", "same link, no install"]];
  done.forEach(([h, d], i) => {
    const x = 0.6 + (i % 2) * 6.15, y = 4.85 + Math.floor(i / 2) * 0.5;
    dot(s, x, y + 0.02, 0.3, "green", "check", `Feedback ${i + 1}`);
    T(s, [{ text: h, options: { bold: true } }, { text: "  ·  " + d, options: { color: C.accent5 } }], { x: x + 0.42, y, w: 5.6, h: 0.34, fontSize: 13, valign: "middle" });
  });
  s.addNotes("All of this runs today on synthetic data, live at prakhar267.github.io/cfo-ai-video-agent. Render time is measured on a laptop without the AI polish step. On the hosted demo, custom videos play as a narrated in-browser presentation; the full version renders an MP4.");

  // ---------- 12. Roadmap ----------
  pres.addSection({ title: "Next steps" });
  s = content("Next steps", "PROPOSED PATH TO PRODUCTION  ·  INDICATIVE TIMING", "Eight weeks from POC to a live pilot");
  const phases = [["plug", "Weeks 1–2", "Connect", "Point the engine at the live GCP database, map QuickBooks accounts to driver groups, real receivables, read-only access", "blue"],
    ["wrench", "Weeks 3–4", "Harden", "Claude on Vertex AI, natural voice incl. Hindi narration, company SSO, audit log", "violet"],
    ["mail", "Weeks 5–8", "Pilot", "Monthly briefings to the CFO and controllers; commentary owners; feedback loop", "green"],
    ["rocket", "Then", "Predict", "Add forecasting on the same engine, using the recorded business context", "amber"]];
  s.addShape(pres.shapes.LINE, { x: 0.95, y: 2.45, w: 11.4, h: 0, line: { color: HEX.line2, width: 2 }, objectName: "Timeline line" });
  phases.forEach(([ic, when, h, d, tone], i) => {
    const x = 0.6 + i * 3.1;
    s.addShape(pres.shapes.OVAL, { x: x - 0.05, y: 2.0, w: 0.9, h: 0.9, fill: { color: C.background2 }, line: { type: "none" }, objectName: `${h} phase gap` });
    dot(s, x, 2.05, 0.8, tone, ic, `${h} phase`);
    T(s, when.toUpperCase(), { x, y: 3.1, w: 2.85, h: 0.3, fontSize: 11, bold: true, charSpacing: 3, color: ICOL[tone].slice(1) });
    T(s, h, { x, y: 3.45, w: 2.85, h: 0.55, fontSize: 24, bold: true, fontFace: THEME.headFontFace });
    T(s, d, { x, y: 4.1, w: 2.75, h: 1.6, fontSize: 14, color: C.text2 });
  });
  s.addNotes("Timing is indicative and depends on access to the production database and on how cleanly QuickBooks account names map to the driver groups. Predictive analytics is deliberately last: it benefits from a few months of recorded management commentary.");

  // ---------- 13. Decisions ----------
  s = pres.addSlide({ masterName: "TITLE", sectionTitle: "Next steps" });
  s.addText("DECISIONS WE NEED", { placeholder: "kicker" });
  s.addText("Four decisions to start the pilot", { placeholder: "title" });
  s.addText("Everything else is ready to go. Try it now on the live demo.", { placeholder: "body" });
  s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x: 6.7, y: 1.1, w: 6.2, h: 5.55, rectRadius: 0.3, fill: { color: HEX.tint }, line: { type: "none" }, objectName: "Decisions tint panel" });
  const asks = [["rocket", "Approve an eight-week pilot", "CFO and controllers as first audience"], ["key", "Grant read-only data access", "a service account on the GCP reporting database"],
    ["users", "Nominate commentary owners", "one person per company to record the why"], ["sitemap", "Choose the delivery channel", "email, Teams or Slack, plus the web app"]];
  asks.forEach(([ic, h, d], i) => {
    const y = 1.45 + i * 1.25;
    card(s, 7.0, y, 5.6, 1.05, `Decision ${i + 1}`);
    dot(s, 7.22, y + 0.18, 0.68, "blue", ic, `Decision ${i + 1}`);
    T(s, h, { x: 8.15, y: y + 0.17, w: 4.3, h: 0.4, fontSize: 17, bold: true });
    T(s, d, { x: 8.15, y: y + 0.56, w: 4.3, h: 0.35, fontSize: 13, color: C.text2 });
  });
  T(s, [{ text: "Live demo  ", options: { bold: true, color: C.accent1 } }, { text: "prakhar267.github.io/cfo-ai-video-agent" }], { x: 0.7, y: 6.15, w: 6.0, h: 0.3, fontSize: 13, color: C.text2 });
  T(s, [{ text: "Code  ", options: { bold: true, color: C.accent1 } }, { text: "github.com/prakhar267/cfo-ai-video-agent" }], { x: 0.7, y: 6.5, w: 6.0, h: 0.3, fontSize: 13, color: C.text2 });
  s.addNotes("Close by asking for the four decisions. Offer the live demo for anyone who wants to try their own questions, in their own language, or make a video from their own points.");

  await pres.writeFile({ fileName: OUT });
  await applyTheme(OUT, THEME);
  console.log("wrote", OUT);
})().catch(e => { console.error(e); process.exit(1); });
