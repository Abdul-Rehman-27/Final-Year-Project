// Phase 8 render check. Run from medical-assistant/frontend after `npm install`:  node tests/render_check.mjs   (the window stub below is only for this script).
globalThis.window = { addEventListener(){}, removeEventListener(){}, parent: {}, location: { search: "", origin: "http://localhost" }, postMessage(){} }; globalThis.document = { addEventListener(){} };
import { createServer } from "vite";
import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
const server = await createServer({ server: { middlewareMode: true }, appType: "custom", logLevel: "error" });
const { default: EmbeddedMessage } = await server.ssrLoadModule("/src/components/EmbeddedMessage.jsx");
const t = (k) => k;
const render = (message) => renderToStaticMarkup(React.createElement(EmbeddedMessage, { t, message, contact: { hospitalNumber: "042-111" }, canReply: true, busy: false }));
const check = (name, ok) => { console.log((ok ? "PASS " : "FAIL ") + name); if (!ok) process.exitCode = 1; };

const plain = render({ role: "assistant", language: "english", content: "How long have you been experiencing these symptoms?", structured: { type: "message", message: "How long have you been experiencing these symptoms?" } });
check("message: plain bubble text shown", plain.includes("How long have you been experiencing"));
check("message: no card/banner/chip/progressbar", !/progressbar|POSSIBLE|Possible causes|border-dashed|oneMoreQuestion|Emergency check/.test(plain));

const old = render({ role: "assistant", language: "english", content: "x", structured: { type: "medical", symptoms: ["headache"], condition: "Tension type", possible_causes: [{ name: "Tension", percent: 70 }, "Dehydration"], quick_tips: ["Rest"], emergency: { level: "not_emergency", reason: "" }, follow_up_question: "OLD QUESTION?" } });
check("medical: card shows causes by name", old.includes("Tension") && old.includes("Dehydration"));
check("medical: old follow_up_question NOT rendered", !old.includes("OLD QUESTION"));
check("medical: no percentage / progress bar", !old.includes("70%") && !old.includes("progressbar") && !old.includes("border-dashed"));

const em = render({ role: "assistant", language: "roman", content: "e", structured: { type: "emergency", message: "Aap jo bata rahe hain woh emergency ho sakti hai.", emergency: { level: "emergency", reason: "Foran madad." } } });
check("emergency: distinct alert with message", em.includes('role="alert"') && em.includes("emergency ho sakti hai") && em.includes("EMERGENCY - foran madad lein"));
check("emergency: hospital number + 1122 added by the app", em.includes("042-111") && em.includes("1122"));
check("emergency: no medical card pieces", !/Possible causes|Mumkin wajohaat|progressbar/.test(em));
const grounded = render({ role: "assistant", language: "english", content: "x", structured: { type: "medical", symptoms: ["headache"], condition: "", possible_causes: ["Tension headache"], quick_tips: [], emergency: { level: "not_emergency", reason: "" }, evidence: "medlineplus", sources: [{ title: "Headache", url: "https://medlineplus.gov/headache.html", source: "MedlinePlus.gov" }, { title: "Bad", url: "javascript:alert(1)", source: "x" }] } });
check("sources: MedlinePlus link drawn with attribution", grounded.includes('href="https://medlineplus.gov/headache.html"') && grounded.includes("MedlinePlus.gov"));
check("sources: a non-https url is never a link", !grounded.includes("javascript:"));
const none = render({ role: "assistant", language: "english", content: "x", structured: { type: "medical", symptoms: ["headache"], condition: "", possible_causes: [], quick_tips: [], emergency: { level: "not_emergency", reason: "" }, evidence: "none", sources: [] } });
check("no evidence: honest note, no causes, no source line", none.includes("No trusted source matched") && !none.includes("Source:"));
const legacy = render({ role: "assistant", language: "english", content: "x", structured: { type: "medical", symptoms: ["headache"], condition: "", possible_causes: ["Tension"], quick_tips: [], emergency: { level: "not_emergency", reason: "" } } });
check("old saved reply (no evidence field): unchanged, no note", !legacy.includes("No trusted source") && !legacy.includes("Source:"));
const why = render({ role: "assistant", language: "english", content: "x", structured: { type: "medical", symptoms: ["fever"], condition: "", possible_causes: ["Viral fever", "Dengue"], cause_evidence: [{ name: "Viral fever", why: "fever with body aches for 3 days" }], quick_tips: [], recommended_specialty: "General Medicine", emergency: { level: "see_doctor_soon", reason: "" } } });
check("causes: the evidence line is shown under its cause", why.includes("Why: ") && why.includes("fever with body aches for 3 days") && why.includes("Dengue"));
check("specialty: the recommended specialist is shown", why.includes("Recommended specialist") && why.includes("General Medicine"));
await server.close();
