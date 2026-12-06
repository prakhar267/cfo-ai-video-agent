// Finance leadership deck for the CFO AI agent POC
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
const OUT = process.argv[2] || path.join(__dirname, "CFO_AI_Agent_Leadership_Briefing.pptx");

const THEME = {
  name: "CFO Intelligence",
  headFontFace: "Cambria",
  bodyFontFace: "Calibri",
  colors: {
    dk1: "09090B", lt1: "FAFAFA", dk2: "131316", lt2: "D4D4D8",
    accent1: "C6F24E", accent2: "FF8A4C", accent3: "D4D4D8", accent4: "FBBF24", accent5: "FF6B6B", accent6: "FBBF24",
    hlink: "C6F24E", folHlink: "D4D4D8",
  },
};
const HEX = { bg: "09090B", card: "131316", line: "2E2E35", ink: "FAFAFA", ink2: "D4D4D8", muted: "71717A", lime: "C6F24E", orange: "FF8A4C", grey: "2E2E35" };

async function icon(Comp, color = "#FFFFFF", size = 256) {
  const svg = ReactDOMServer.renderToStaticMarkup(React.createElement(Comp, { color, size: String(size) }));
  const buf = await sharp(Buffer.from(svg)).png().toBuffer();
  return "image/png;base64," + buf.toString("base64");
}

(async () => {
  const pres = new pptxgen();
  pres.layout = "LAYOUT_WIDE"; // 13.33 x 7.5
  pres.title = "CFO AI Agent: automated video briefings and finance analyst";
  pres.author = "Finance Systems";
  pres.subject = "Proof of concept briefing for Finance leadership";
  pres.theme = { headFontFace: THEME.headFontFace, bodyFontFace: THEME.bodyFontFace };
  const C = pres.SchemeColor;

  // ---------- layouts ----------
  pres.defineSlideMaster({
    title: "TITLE",
    background: { color: C.text1 },
    objects: [
      { placeholder: { options: { name: "kicker", type: "body", x: 0.7, y: 1.55, w: 6.0, h: 0.4, fontSize: 12, bold: true, color: C.accent1, charSpacing: 3, margin: 0 }, text: "" } },
      { placeholder: { options: { name: "title", type: "title", x: 0.7, y: 2.0, w: 6.0, h: 2.0, fontSize: 44, bold: true, color: C.background1, valign: "top", align: "left", margin: 0 }, text: "" } },
      { placeholder: { options: { name: "body", type: "body", x: 0.7, y: 4.15, w: 5.6, h: 1.3, fontSize: 18, color: C.background2, valign: "top", align: "left", margin: 0 }, text: "" } },
    ],
  });
  pres.defineSlideMaster({
    title: "CONTENT",
    background: { color: C.text1 },
    margin: [0.5, 0.6, 0.6, 0.6],
    objects: [
      { placeholder: { options: { name: "kicker", type: "body", x: 0.6, y: 0.38, w: 9, h: 0.3, fontSize: 11, bold: true, color: C.accent1, charSpacing: 3, margin: 0 }, text: "" } },
      { placeholder: { options: { name: "title", type: "title", x: 0.6, y: 0.68, w: 12.1, h: 0.85, fontSize: 36, bold: true, color: C.background1, valign: "top", align: "left", margin: 0 }, text: "" } },
      { text: { text: "CFO Intelligence  ·  Proof of concept  ·  synthetic demo data", options: { x: 0.6, y: 7.05, w: 8, h: 0.25, fontSize: 10, color: C.background2, margin: 0 } } },
    ],
    slideNumber: { x: 12.3, y: 7.05, w: 0.45, h: 0.25, fontSize: 10, color: "71717A", align: "right" },
  });

  const KEYS = { video: fa.FaCirclePlay, chat: fa.FaComments, pen: fa.FaPenToSquare, shield: fa.FaShieldHalved, calc: fa.FaCalculator,
    lock: fa.FaLock, flask: fa.FaListCheck, db: fa.FaDatabase, gear: fa.FaGears, users: fa.FaUserTie, qb: fa.FaFileInvoiceDollar,
    flag: fa.FaTriangleExclamation, plug: fa.FaPlug, wrench: fa.FaScrewdriverWrench, rocket: fa.FaRocket, chart: fa.FaChartLine,
    mail: fa.FaEnvelopeOpenText, key: fa.FaKey, sitemap: fa.FaSitemap };
  const I = {}, D = {};
  for (const [k, comp] of Object.entries(KEYS)) { I[k] = await icon(comp, "#FAFAFA"); D[k] = await icon(comp, "#1A2600"); }
  const LIGHT = new Set([C.accent1, C.accent3, C.accent4, C.accent6]);

  const card = (s, x, y, w, h, name, fill = C.text2) =>
    s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x, y, w, h, rectRadius: 0.14, fill: { color: fill }, line: { color: HEX.line, width: 0.75 }, objectName: name });
  const dot = (s, x, y, d, color, key, name) => {
    const img = (LIGHT.has(color) ? D : I)[key];
    s.addShape(pres.shapes.OVAL, { x, y, w: d, h: d, fill: { color }, line: { type: "none" }, objectName: name + " circle" });
    const p = d * 0.27;
    s.addImage({ data: img, x: x + p, y: y + p, w: d - 2 * p, h: d - 2 * p, objectName: name + " icon", altText: name });
  };
  const T = (s, text, o) => s.addText(text, { isTextBox: true, margin: 0, color: C.background1, fontSize: 14, valign: "top", ...o });
  const content = (sectionTitle, kicker, title) => {
    const s = pres.addSlide({ masterName: "CONTENT", sectionTitle });
    s.addText(kicker, { placeholder: "kicker" });
    s.addText(title, { placeholder: "title" });
    return s;
  };
  const framedImage = (s, file, x, y, w, h, name) => {
    s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x: x - 0.06, y: y - 0.06, w: w + 0.12, h: h + 0.12, rectRadius: 0.1, fill: { color: C.text2 }, line: { color: HEX.line, width: 0.75 },
      shadow: { type: "outer", color: "000000", opacity: 0.45, blur: 18, offset: 6, angle: 90 }, objectName: name + " frame" });
    s.addImage({ path: path.join(IMG, file), x, y, w, h, objectName: name, altText: name });
  };

  // ---------- 1. Title ----------
  pres.addSection({ title: "Introduction" });
  let s = pres.addSlide({ masterName: "TITLE", sectionTitle: "Introduction" });
  s.addText("CFO INTELLIGENCE  ·  PROOF OF CONCEPT", { placeholder: "kicker" });
  s.addText("From dashboards to briefings", { placeholder: "title" });
  s.addText("An AI agent that tells Finance leadership what moved, what drove it, and what still needs an explanation", { placeholder: "body" });
  framedImage(s, "app_hero.png", 7.05, 1.55, 5.6, 3.5, "Screenshot of the CFO Intelligence app");
  T(s, "December 2026", { x: 0.7, y: 6.55, w: 4, h: 0.3, fontSize: 12, color: C.background2 });
  s.addNotes("Purpose: show leadership a working proof of concept and agree a pilot. Everything you will see runs on synthetic data shaped exactly like our QuickBooks ledger, so we can demo freely; switching to live data is a one-file change.");

  // ---------- 2. Where we are ----------
  s = content("Introduction", "WHERE WE ARE", "We automated the data. Next, we automate the story");
  const steps = [
    ["QuickBooks to GCP", "API extraction already loads every company's ledger into our GCP database", "Done", "2E2E35", "qb"],
    ["Dynamic dashboards", "Transformations and dashboards replaced the Excel pack; no manual work", "Done", "2E2E35", "chart"],
    ["Briefings and analyst", "An AI agent turns the same data into narrated videos and answers questions", "This POC", C.accent1, "video"],
  ];
  steps.forEach(([h, d, tag, col, ic], i) => {
    const x = 0.6 + i * 4.15;
    card(s, x, 1.85, 3.85, 2.75, `Step ${i + 1} card`);
    dot(s, x + 0.3, 2.15, 0.7, col, ic, `Step ${i + 1}`);
    s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x: x + 2.55, y: 2.3, w: 1.0, h: 0.38, rectRadius: 0.19, fill: { color: col === C.accent1 ? C.accent1 : C.accent3 }, line: { type: "none" }, objectName: `Step ${i + 1} status` });
    T(s, tag, { x: x + 2.55, y: 2.3, w: 1.0, h: 0.38, fontSize: 11, bold: true, color: C.text1, align: "center", valign: "middle" });
    T(s, h, { x: x + 0.3, y: 3.05, w: 3.3, h: 0.45, fontSize: 20, bold: true, fontFace: THEME.headFontFace });
    T(s, d, { x: x + 0.3, y: 3.55, w: 3.3, h: 0.95, fontSize: 14, color: C.background2 });
    if (i < 2) s.addShape(pres.shapes.LINE, { x: x + 3.88, y: 3.22, w: 0.24, h: 0, line: { color: HEX.muted, width: 1.5, endArrowType: "triangle" }, objectName: `Arrow ${i + 1}` });
  });
  [["~40%", "efficiency already delivered by automating the pack"], ["8.5 yrs", "of monthly history the agent uses for context"], ["0", "manual steps from ledger to video briefing"]].forEach(([n, l], i) => {
    const x = 0.6 + i * 4.15;
    T(s, n, { x, y: 5.0, w: 3.85, h: 0.95, fontSize: 54, bold: true, color: i === 0 ? C.accent1 : C.background1, fontFace: THEME.headFontFace });
    T(s, l, { x, y: 5.95, w: 3.6, h: 0.6, fontSize: 14, color: C.background2 });
  });
  s.addNotes("The heavy lifting is done: data extraction and dashboards already save about 40% of effort. The dashboard gives more detail than leadership needs. The gap is interpretation: someone still has to read it and explain the movements. That is what this agent does.");

  // ---------- 3. What leadership gets ----------
  pres.addSection({ title: "What it does" });
  s = content("What it does", "WHAT LEADERSHIP GETS", "Three things, built on the data we already have");
  const gets = [
    ["video", C.accent1, "A video briefing every month", "A 4 to 5 minute narrated report on revenue, cost of sales and overheads with their drivers, against last month, last quarter or the same period last year."],
    ["chat", C.accent2, "An analyst on call", "Ask in plain English. Answers drill from the total to account group, account, company and customer, with every figure taken from the ledger."],
    ["pen", C.accent3, "A register of the why", "Unusual movements are flagged for management. A one-line explanation is captured once and reused in every later video and answer."],
  ];
  gets.forEach(([ic, col, h, d], i) => {
    const x = 0.6 + i * 4.15;
    card(s, x, 1.9, 3.85, 4.6, `Benefit ${i + 1} card`);
    dot(s, x + 0.35, 2.25, 0.95, col, ic, `Benefit ${i + 1}`);
    T(s, h, { x: x + 0.35, y: 3.5, w: 3.2, h: 0.95, fontSize: 22, bold: true, fontFace: THEME.headFontFace });
    T(s, d, { x: x + 0.35, y: 4.5, w: 3.2, h: 1.8, fontSize: 15, color: C.background2 });
  });
  s.addNotes("Audience is Finance leadership, so the scope is deliberately narrow: revenue, cost of sales, overheads and what drove them. The video replaces reading a dashboard; the analyst replaces sending a question to the team and waiting; the register captures business context the ledger never had.");

  // ---------- 4. Video briefing ----------
  s = content("What it does", "DEMO 1  ·  THE VIDEO BRIEFING", "A narrated quarterly briefing, rendered in 40 seconds");
  framedImage(s, "video_frame.png", 0.66, 1.9, 7.9, 4.44, "Frame from the generated video briefing");
  card(s, 8.95, 1.84, 3.75, 4.56, "Chapter list card");
  T(s, "9 CHAPTERS", { x: 9.25, y: 2.05, w: 3.2, h: 0.3, fontSize: 11, bold: true, color: C.accent1, charSpacing: 3 });
  const chapters = ["Executive overview", "Revenue performance", "Cost of sales", "Gross profit and margin", "Operating expenses", "Profit bridge", "Company performance", "Historical context", "Highlights and review items"];
  T(s, chapters.map((c, i) => ({ text: `${i + 1}   ${c}`, options: { breakLine: i < chapters.length - 1, paraSpaceAfter: 7 } })), { x: 9.25, y: 2.45, w: 3.25, h: 3.8, fontSize: 14, color: C.background1 });
  T(s, "Voice-over, burnt-in captions, a subtitle file and a transcript, all from one command or one click", { x: 0.6, y: 6.45, w: 8.0, h: 0.4, fontSize: 13, color: C.background2, italic: true });
  s.addNotes("Play the sample video here if time allows (docs/sample in the repo). Every sentence is generated from computed facts; captions match the narration exactly. The same pipeline runs for any month, quarter or year, for the group or a single company.");

  // ---------- 5. Cockpit ----------
  s = content("What it does", "DEMO 2  ·  THE COCKPIT", "Every KPI, trend and driver on one screen");
  framedImage(s, "app_full.png", 0.66, 1.85, 8.3, 4.95, "Screenshot of the CFO Intelligence dashboard");
  const feats = [["AI briefing", "headline and summary written from the numbers"], ["KPI tiles", "change vs comparison plus an 8-period trend"], ["Profit bridge", "what moved net profit, step by step"], ["Needs attention", "unusual movements with Ask why and Add reason"], ["Analyst chat", "questions answered from the ledger"]];
  feats.forEach(([h, d], i) => {
    const y = 1.9 + i * 0.98;
    s.addShape(pres.shapes.OVAL, { x: 9.35, y: y + 0.05, w: 0.36, h: 0.36, fill: { color: C.accent1 }, line: { type: "none" }, objectName: `Feature ${i + 1} marker` });
    T(s, String(i + 1), { x: 9.35, y: y + 0.05, w: 0.36, h: 0.36, fontSize: 12, bold: true, align: "center", valign: "middle", color: C.text1 });
    T(s, h, { x: 9.9, y, w: 2.9, h: 0.35, fontSize: 16, bold: true });
    T(s, d, { x: 9.9, y: y + 0.36, w: 2.9, h: 0.5, fontSize: 13, color: C.background2 });
  });
  s.addNotes("This is the web app. The headline at the top is written by the system from the figures, for whichever period and company is selected. Clicking any tile or flag asks the analyst to explain it.");

  // ---------- 6. Drill-down ----------
  pres.addSection({ title: "How it thinks" });
  s = content("How it thinks", "DRILL-DOWN EXAMPLE  ·  Q1 FY2027 VS Q4 FY2026", "Overheads rose $200.5K. The agent shows where");
  card(s, 0.6, 1.85, 6.9, 4.95, "Overheads chart card");
  T(s, "CHANGE IN OVERHEADS BY DRIVER", { x: 0.9, y: 2.1, w: 6.3, h: 0.3, fontSize: 11, bold: true, color: C.background2, charSpacing: 3 });
  const ovh = [["Employee Costs", 131.5], ["Marketing", 28.2], ["Professional Fees", 12.5], ["Technology & Software", 11.7], ["Other Overheads", 11.5], ["Travel", 2.6]];
  ovh.forEach(([n, v], i) => {
    const y = 2.55 + i * 0.6, maxW = 2.9, w = Math.max(0.08, v / 131.5 * maxW);
    T(s, n, { x: 0.9, y, w: 2.3, h: 0.42, fontSize: 14, color: C.background2, valign: "middle" });
    s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x: 3.3, y: y + 0.07, w: maxW, h: 0.28, rectRadius: 0.14, fill: { color: "202026" }, line: { type: "none" }, objectName: n + " track" });
    s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x: 3.3, y: y + 0.07, w, h: 0.28, rectRadius: 0.14, fill: { color: i === 0 ? C.accent2 : "8A8A93" }, line: { type: "none" }, objectName: n + " bar" });
    T(s, "+$" + v.toFixed(1) + "K", { x: 6.3, y, w: 1.0, h: 0.42, fontSize: 14, bold: true, align: "right", valign: "middle", color: i === 0 ? C.accent2 : C.background1 });
  });
  T(s, "Total +$200.5K (+18.5%) vs Q4 FY2026", { x: 0.9, y: 6.3, w: 6.3, h: 0.3, fontSize: 12, italic: true, color: C.background2 });
  const drill = [["Employee Costs", "+$131.5K", "65.6% of the rise  ·  −1.7 pp net margin", C.accent1],
    ["Wages and salaries", "+$116.7K", "the account inside Employee Costs", C.accent2],
    ["Company A", "+$73.9K", "the company behind most of the increase", C.accent3]];
  drill.forEach(([h, n, d, col], i) => {
    const y = 1.85 + i * 1.72;
    card(s, 7.85, y, 4.85, 1.38, `Drill level ${i + 1}`);
    s.addShape(pres.shapes.OVAL, { x: 8.1, y: y + 0.46, w: 0.46, h: 0.46, fill: { color: col }, line: { type: "none" }, objectName: `Drill level ${i + 1} marker` });
    T(s, String(i + 1), { x: 8.1, y: y + 0.46, w: 0.46, h: 0.46, fontSize: 14, bold: true, align: "center", valign: "middle", color: C.text1 });
    T(s, h, { x: 8.8, y: y + 0.2, w: 2.4, h: 0.4, fontSize: 17, bold: true });
    T(s, n, { x: 10.9, y: y + 0.2, w: 1.6, h: 0.4, fontSize: 17, bold: true, align: "right", color: C.accent2 });
    T(s, d, { x: 8.8, y: y + 0.68, w: 3.7, h: 0.5, fontSize: 13, color: C.background2 });
    if (i < 2) s.addShape(pres.shapes.LINE, { x: 8.33, y: y + 1.4, w: 0, h: 0.32, line: { color: HEX.muted, width: 1.5, endArrowType: "triangle" }, objectName: `Drill arrow ${i + 1}` });
  });
  s.addNotes("This is a real answer from the POC. Ask 'why did overheads rise last quarter?' and the agent decomposes the movement, then drills into the biggest driver by account and by company. Every layer reconciles to the layer above, to the cent.");

  // ---------- 7. What vs why ----------
  s = content("How it thinks", "WHAT VS WHY", "The data shows what moved. Management supplies why");
  const flags = [["Marketing", "+58.5%", "+$28.2K  ·  usually +8.2% for this quarter", "7.1σ"], ["Employee Costs", "+17.3%", "+$131.5K  ·  usually +5.6% for this quarter", "3.0σ"]];
  T(s, "FLAGGED AUTOMATICALLY IN Q1 FY2027", { x: 0.6, y: 1.9, w: 6, h: 0.3, fontSize: 11, bold: true, color: C.accent6, charSpacing: 3 });
  flags.forEach(([g, p, d, z], i) => {
    const y = 2.35 + i * 1.6;
    card(s, 0.6, y, 5.9, 1.36, `Flag ${i + 1} card`);
    dot(s, 0.85, y + 0.33, 0.7, C.accent6, "flag", `Flag ${i + 1}`);
    T(s, [{ text: g + "  ", options: { bold: true } }, { text: p, options: { bold: true, color: C.accent5 } }], { x: 1.8, y: y + 0.25, w: 3.6, h: 0.45, fontSize: 19 });
    T(s, d, { x: 1.8, y: y + 0.74, w: 3.9, h: 0.4, fontSize: 13, color: C.background2 });
    T(s, z, { x: 5.4, y: y + 0.28, w: 0.9, h: 0.4, fontSize: 15, bold: true, align: "right", color: C.accent6 });
  });
  T(s, "σ = how far the movement sits from the same transition in each of the last 7 years. Only material movements (at least 0.4% of revenue) are flagged.", { x: 0.6, y: 5.7, w: 5.9, h: 0.8, fontSize: 12, color: C.background2, italic: true });
  const loop = [["The agent flags it", "and asks management to confirm the driver; it never guesses a reason"], ["Finance adds one line", "e.g. \"Brand campaign for Company B approved in July\""], ["Every later report uses it", "the video and chat quote the reason and the flag clears"]];
  loop.forEach(([h, d], i) => {
    const y = 1.9 + i * 1.55;
    card(s, 7.0, y, 5.7, 1.3, `Loop step ${i + 1}`);
    T(s, String(i + 1), { x: 7.25, y: y + 0.22, w: 0.6, h: 0.8, fontSize: 40, bold: true, color: C.accent1, fontFace: THEME.headFontFace });
    T(s, h, { x: 8.0, y: y + 0.22, w: 4.5, h: 0.4, fontSize: 17, bold: true });
    T(s, d, { x: 8.0, y: y + 0.65, w: 4.5, h: 0.55, fontSize: 13, color: C.background2 });
  });
  T(s, "This builds the business context that forecasting will need", { x: 7.0, y: 6.55, w: 5.7, h: 0.35, fontSize: 13, color: C.accent1, italic: true });
  s.addNotes("Eight years of data tell us what went wrong, but not why; that context was never recorded. The agent is honest about it: it flags what is statistically unusual and asks. Note that the November software renewals are not flagged, because they happen every year. Both flags here are real events seeded in the test data: a marketing campaign and new hires.");

  // ---------- 8. Trust ----------
  s = content("How it thinks", "CONTROLS", "Numbers you can sign off");
  const ctrls = [["calc", C.accent1, "Deterministic engine", "All maths runs in plain, auditable code. Same input, same answer, every time."],
    ["lock", C.accent2, "AI never calculates", "The model only chooses which analysis to run and words the result; it cannot invent a figure."],
    ["shield", C.accent3, "Numbers guardrail", "Any AI-written sentence containing a figure not in the computed facts is rejected and replaced."],
    ["flask", C.accent4, "Reconciled and tested", "22 automated tests: drivers sum to totals, companies sum to group, the profit bridge closes."]];
  ctrls.forEach(([ic, col, h, d], i) => {
    const x = 0.6 + (i % 2) * 6.15, y = 1.9 + Math.floor(i / 2) * 2.45;
    card(s, x, y, 5.95, 2.2, `Control ${i + 1} card`);
    dot(s, x + 0.35, y + 0.4, 0.85, col, ic, `Control ${i + 1}`);
    T(s, h, { x: x + 1.5, y: y + 0.38, w: 4.2, h: 0.45, fontSize: 20, bold: true, fontFace: THEME.headFontFace });
    T(s, d, { x: x + 1.5, y: y + 0.9, w: 4.2, h: 1.1, fontSize: 14, color: C.background2 });
  });
  s.addNotes("This is the slide for the controllers. The design principle is that AI handles language, never arithmetic. In production we add an audit log of every question and every tool call.");

  // ---------- 9. Architecture ----------
  pres.addSection({ title: "How it is built" });
  s = content("How it is built", "ARCHITECTURE", "It sits on top of what we already run");
  const boxes = [["qb", "QuickBooks Online", "source ledgers", "Existing", 0.6], ["db", "GCP database", "existing pipeline", "Existing", 3.05], ["gear", "KPI and variance engine", "drivers, history, anomalies", "New", 5.5]];
  boxes.forEach(([ic, h, d, tag, x]) => {
    card(s, x, 2.55, 2.15, 2.1, h + " box");
    dot(s, x + 0.72, 2.75, 0.7, tag === "New" ? C.accent1 : "2E2E35", ic, h);
    T(s, h, { x: x + 0.15, y: 3.55, w: 1.85, h: 0.6, fontSize: 14, bold: true, align: "center" });
    T(s, d, { x: x + 0.15, y: 4.12, w: 1.85, h: 0.4, fontSize: 12, color: C.background2, align: "center" });
    T(s, tag.toUpperCase(), { x, y: 2.2, w: 2.15, h: 0.3, fontSize: 10, bold: true, align: "center", charSpacing: 3, color: tag === "New" ? C.accent1 : C.background2 });
  });
  [2.78, 5.23].forEach((x, i) => s.addShape(pres.shapes.LINE, { x, y: 3.6, w: 0.24, h: 0, line: { color: HEX.muted, width: 1.5, endArrowType: "triangle" }, objectName: `Flow arrow ${i + 1}` }));
  const agents = [["video", "Video briefing agent", "script, slides, voice, MP4", 1.95], ["chat", "Analyst chat agent", "8 read-only analysis tools", 3.85]];
  agents.forEach(([ic, h, d, y]) => {
    card(s, 8.15, y, 2.45, 1.55, h + " box");
    dot(s, 8.35, y + 0.42, 0.7, C.accent3, ic, h);
    T(s, h, { x: 9.15, y: y + 0.33, w: 1.35, h: 0.6, fontSize: 13, bold: true });
    T(s, d, { x: 9.15, y: y + 0.92, w: 1.35, h: 0.5, fontSize: 11, color: C.background2 });
  });
  s.addShape(pres.shapes.LINE, { x: 7.68, y: 3.6, w: 0.45, h: -0.9, line: { color: HEX.muted, width: 1.5, endArrowType: "triangle" }, objectName: "Flow to video" });
  s.addShape(pres.shapes.LINE, { x: 7.68, y: 3.6, w: 0.45, h: 1.0, line: { color: HEX.muted, width: 1.5, endArrowType: "triangle" }, objectName: "Flow to chat" });
  card(s, 11.05, 2.55, 1.65, 2.1, "Leadership box");
  dot(s, 11.53, 2.75, 0.7, C.accent2, "users", "Finance leadership");
  T(s, "Finance leadership", { x: 11.1, y: 3.55, w: 1.55, h: 0.6, fontSize: 13, bold: true, align: "center" });
  T(s, "email · Teams · web", { x: 11.1, y: 4.12, w: 1.55, h: 0.4, fontSize: 11, color: C.background2, align: "center" });
  [[10.62, 2.72, 0.4, 0.6], [10.62, 4.62, 0.4, -0.75]].forEach(([x, y, w, h], i) => s.addShape(pres.shapes.LINE, { x, y, w, h, line: { color: HEX.muted, width: 1.5, endArrowType: "triangle" }, objectName: `Flow to leadership ${i + 1}` }));
  const tags = ["Claude on Vertex AI", "Google Text-to-Speech", "Cloud Run", "Cloud Scheduler", "Cloud Storage", "SSO via IAP"];
  T(s, "PRODUCTION ON OUR GCP ESTATE", { x: 0.6, y: 5.45, w: 6, h: 0.3, fontSize: 11, bold: true, color: C.accent1, charSpacing: 3 });
  tags.forEach((t, i) => {
    const x = 0.6 + i * 2.03;
    s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x, y: 5.85, w: 1.88, h: 0.46, rectRadius: 0.23, fill: { color: C.text2 }, line: { color: HEX.line, width: 0.75 }, objectName: t + " tag" });
    T(s, t, { x, y: 5.85, w: 1.88, h: 0.46, fontSize: 12, align: "center", valign: "middle", color: C.background2 });
  });
  s.addNotes("Nothing upstream changes. The new engine reads the existing database through a read-only account. Claude runs on Vertex AI inside our Google Cloud project, so data stays in our estate and on our existing billing.");

  // ---------- 10. Results ----------
  s = content("How it is built", "POC RESULTS", "What the proof of concept already does");
  const stats = [["~40s", "to render a 4 to 5 minute briefing on a laptop", C.accent1], ["33", "quarters of history behind every comparison", C.accent2], ["9", "chapters, structured automatically", C.accent3], ["100%", "of figures traceable to the ledger", C.accent4]];
  stats.forEach(([n, l, col], i) => {
    const x = 0.6 + i * 3.1;
    card(s, x, 1.9, 2.9, 2.6, `Stat ${i + 1}`);
    T(s, n, { x: x + 0.3, y: 2.2, w: 2.4, h: 1.1, fontSize: 60, bold: true, color: col, fontFace: THEME.headFontFace });
    T(s, l, { x: x + 0.3, y: 3.4, w: 2.35, h: 0.9, fontSize: 14, color: C.background2 });
  });
  const done = ["Monthly and quarterly videos generated on a schedule, tested end to end", "Any month, quarter or year; vs prior period or same period last year; group or single company", "Chat answers drill to account, company and customer", "Works with no AI key (template mode); Claude adds natural wording and open questions"];
  T(s, done.map((d, i) => ({ text: d, options: { bullet: true, breakLine: i < done.length - 1, paraSpaceAfter: 8 } })), { x: 0.6, y: 4.85, w: 12.0, h: 1.9, fontSize: 15, color: C.background1 });
  s.addNotes("All of this runs today on synthetic data. The 40 seconds is measured on a laptop, without the AI polish step.");

  // ---------- 11. Roadmap ----------
  pres.addSection({ title: "Next steps" });
  s = content("Next steps", "PROPOSED PATH TO PRODUCTION  ·  INDICATIVE TIMING", "Eight weeks from POC to a live pilot");
  const phases = [["plug", "Weeks 1–2", "Connect", "Point the engine at the live GCP database, map QuickBooks accounts to driver groups, read-only access", C.accent1],
    ["wrench", "Weeks 3–4", "Harden", "Claude on Vertex AI, natural voice, company SSO, audit log of every question", C.accent2],
    ["mail", "Weeks 5–8", "Pilot", "Monthly briefings to the CFO and controllers; commentary owners; feedback loop", C.accent3],
    ["rocket", "Then", "Predict", "Add forecasting on the same engine, using the recorded business context", C.accent4]];
  s.addShape(pres.shapes.LINE, { x: 0.95, y: 2.45, w: 11.4, h: 0, line: { color: HEX.line, width: 2 }, objectName: "Timeline line" });
  phases.forEach(([ic, when, h, d, col], i) => {
    const x = 0.6 + i * 3.1;
    dot(s, x + 0.0, 2.05, 0.8, col, ic, `${h} phase`);
    T(s, when.toUpperCase(), { x, y: 3.1, w: 2.85, h: 0.3, fontSize: 11, bold: true, charSpacing: 3, color: col });
    T(s, h, { x, y: 3.45, w: 2.85, h: 0.55, fontSize: 24, bold: true, fontFace: THEME.headFontFace });
    T(s, d, { x, y: 4.1, w: 2.75, h: 1.6, fontSize: 14, color: C.background2 });
  });
  s.addNotes("Timing is indicative and depends on access to the production database and on how cleanly QuickBooks account names map to the driver groups. Predictive analytics is deliberately last: it benefits from a few months of recorded management commentary.");

  // ---------- 12. Decisions ----------
  s = pres.addSlide({ masterName: "TITLE", sectionTitle: "Next steps" });
  s.addText("DECISIONS WE NEED", { placeholder: "kicker" });
  s.addText("Four decisions to start the pilot", { placeholder: "title" });
  s.addText("Everything else is ready to go", { placeholder: "body" });
  const asks = [["rocket", "Approve an eight-week pilot", "CFO and controllers as first audience"], ["key", "Grant read-only data access", "a service account on the GCP reporting database"],
    ["users", "Nominate commentary owners", "one person per company to record the why"], ["sitemap", "Choose the delivery channel", "email, Teams or Slack, plus the web app"]];
  asks.forEach(([ic, h, d], i) => {
    const y = 1.5 + i * 1.25;
    card(s, 7.0, y, 5.7, 1.05, `Decision ${i + 1}`);
    dot(s, 7.22, y + 0.18, 0.68, C.accent1, ic, `Decision ${i + 1}`);
    T(s, h, { x: 8.15, y: y + 0.17, w: 4.4, h: 0.4, fontSize: 17, bold: true });
    T(s, d, { x: 8.15, y: y + 0.56, w: 4.4, h: 0.35, fontSize: 13, color: C.background2 });
  });
  T(s, "Code, sample videos and architecture: github.com/prakhar267/cfo-ai-video-agent", { x: 0.7, y: 6.55, w: 6.2, h: 0.3, fontSize: 12, color: C.background2 });
  s.addNotes("Close by asking for the four decisions. Offer a live demo of the web app and the chat for anyone who wants to try their own questions.");

  await pres.writeFile({ fileName: OUT });
  await applyTheme(OUT, THEME);
  console.log("wrote", OUT);
})().catch(e => { console.error(e); process.exit(1); });
