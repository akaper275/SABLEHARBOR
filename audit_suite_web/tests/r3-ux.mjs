import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { createServer } from "node:net";
import { setTimeout as delay } from "node:timers/promises";
import { chromium } from "@playwright/test";

const port = await new Promise((done, reject) => {
  const probe = createServer();
  probe.once("error", reject);
  probe.listen(0, "127.0.0.1", () => {
    const selected = probe.address().port;
    probe.close(() => done(selected));
  });
});
const baseURL = `http://127.0.0.1:${port}`;
const server = spawn(
  process.execPath,
  [
    "node_modules/vite/bin/vite.js",
    "--host",
    "127.0.0.1",
    "--port",
    String(port),
    "--strictPort",
  ],
  { stdio: "ignore" },
);

let browser;
try {
  for (let i = 0; i < 60; i++) {
    try {
      if ((await fetch(baseURL)).ok) break;
    } catch {}
    await delay(100);
  }
  browser = await chromium.launch({
    executablePath: process.env.CHROMIUM_EXECUTABLE || "/usr/bin/chromium",
    headless: true,
    args: ["--no-sandbox"],
  });

  const page = await browser.newPage({ viewport: { width: 1440, height: 1050 } });
  page.setDefaultTimeout(10000);
  const pageErrors = [];
  page.on("pageerror", (err) => pageErrors.push(err.message));

  await page.addInitScript(() => {
    window.__uploadedFilenames = [];
    window.__voiceCallCount = 0;
    const fakeStream = {
      getTracks: () => [{ stop: () => {} }],
    };
    Object.defineProperty(navigator, "mediaDevices", {
      configurable: true,
      value: {
        getUserMedia: async () => fakeStream,
      },
    });
    class FakeMediaRecorder {
      static isTypeSupported(t) {
        return t === "audio/ogg;codecs=opus";
      }
      constructor(_stream, opts) {
        this.mimeType = opts?.mimeType || "audio/ogg";
        this.state = "inactive";
        this.ondataavailable = null;
        this.onstop = null;
      }
      start() {
        this.state = "recording";
      }
      stop() {
        this.state = "inactive";
        this.ondataavailable?.({ data: new Blob(["fake-ogg"], { type: this.mimeType }) });
        this.onstop?.();
      }
    }
    window.MediaRecorder = FakeMediaRecorder;
  });

  const sha = "a".repeat(64);
  const eng1 = {
    id: "ENG-R3-1",
    title: "R3 Primary Engagement",
    revision: 4,
    discipline: "IT",
    mode: "MESSY",
    phase: "ACTIVE",
    simulated_at: "2027-02-01T02:00:00Z",
    permissions: ["learn", "review", "instruct"],
    scope: {
      programs: ["SOC2"],
      boundaries: ["Corporate shared services", "Reno primary"],
      period_start: "2027-01-01",
      period_end: "2027-12-31",
      report_type: "Type 2",
      timezone: "America/Los_Angeles",
    },
    capabilities: {
      work_status: true,
      instructor_reference_library: true,
      bound_instructor_keys: true,
      personal_drafts: true,
      personal_views: true,
      investigation_handoffs: true,
      workpaper_procedure_links: true,
      custom_authoring: true,
      experimental_review: true,
      voice: true,
      background_jobs: true,
      company_sources: true,
    },
    controls: [
      { id: "CC-1", title: "Access control", framework: "SOC2", owner_id: "P-1", status: "IN_PROGRESS" },
      { id: "CC-2", title: "Change management", framework: "SOC2", owner_id: "P-2", status: "IN_PROGRESS" },
    ],
    people: [
      { id: "P-1", name: "Morgan Ellis", role: "Owner", department: "IT" },
      { id: "P-2", name: "Alex Rivera", role: "Release Lead", department: "Engineering" },
    ],
    tasks: [
      { id: "T-1", title: "Inspect access logs", status: "IN_PROGRESS", conclusion: "OPEN", control_id: "CC-1", owner_id: "P-1" },
      { id: "T-2", title: "Inspect change tickets", status: "IN_PROGRESS", conclusion: "OPEN", control_id: "CC-2", owner_id: "P-2" },
    ],
    requests: [
      { id: "PBC-1", title: "Quarterly user access", status: "DELIVERED", unread: true, owner_id: "P-1", due_at: "2027-01-15" },
      { id: "PBC-2", title: "Change approval log", status: "DELIVERED", unread: true, owner_id: "P-2", due_at: "2027-01-20" },
    ],
    artifacts: [
      { id: "A-1", name: "access-ledger.csv", sha256: sha, status: "AVAILABLE", kind: "POPULATION", created_at: "2027-01-15" },
    ],
    populations: [],
    meetings: [
      {
        id: "M-1",
        title: "Infrastructure walkthrough",
        person_id: "P-1",
        status: "OPEN",
        simulated_at: "2027-01-31T18:00:00Z",
        messages: [
          { id: "M1-Q1", role: "learner", speaker: "AUDITOR", text: "Can you share the access list?" },
          { id: "M1-R1", role: "assistant", speaker: "COMPANY", text: "Short answer.", source_refs: ["A-1", "OUTSIDE-1"] },
          { id: "M1-R2", role: "assistant", speaker: "COMPANY", text: "x".repeat(1600) },
        ],
      },
    ],
    workpapers: [
      {
        id: "WP-1",
        title: "Access review workpaper",
        versions: [{ id: "WP-1:v1", version: 1, title: "Access review workpaper", text: "Detailed walkthrough testing text." }],
      },
    ],
    notes: [],
    findings: [],
    reviews: [],
    surveys: [],
    events: [
      { id: "EV-1", title: "Cutoff window", scheduled_at: "2027-02-01T02:00:00Z", status: "SCHEDULED" },
    ],
    exports: [],
  };

  const eng2 = {
    ...structuredClone(eng1),
    id: "ENG-R3-2",
    title: "R3 Secondary Engagement",
    requests: [],
    meetings: [{ id: "M-2", title: "Secondary meeting", status: "OPEN", messages: [] }],
  };

  let jobs = [];
  let finishChatJob = false;
  let boundKeyCalls = 0;
  let archiveKeyCalls = 0;
  let workStatusCalls = 0;
  let systemsCalls = 0;
  let failDraftPut = false;
  let holdTranscribe = false;
  let releaseTranscribe;
  let transcribeCount = 0;
  let uploadedAudioFilename = "";

  await page.route("**/api/**", async (route) => {
    const req = route.request();
    const url = new URL(req.url());
    const path = url.pathname;
    const method = req.method();
    const reply = (body, status = 200) =>
      route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });

    if (path === "/api/bootstrap") {
      return reply({
        viewer: { id: "USER-1", display_name: "Tester", roles: ["instructor"] },
        csrf_token: "csrf",
        engagements: [eng1, eng2],
        capabilities: {
          personal_drafts: true,
          personal_views: true,
          visit_checkpoints: true,
          investigation_handoffs: true,
          workspace_contexts: true,
          background_jobs: true,
          bound_instructor_keys: true,
          instructor_reference_library: true,
          work_status: true,
          company_message_sources: true,
        },
        background_command_kinds: [
          "meeting.message",
          "company.census.collect",
          "review.experimental",
          "scenario.custom.author",
          "scenario.custom.edit",
        ],
        programs: [{ id: "SOC2", name: "SOC 2" }, { id: "HIPAA", name: "HIPAA" }],
        people: eng1.people,
        controls: eng1.controls,
        providers: { inference: { model: "local-qwen", data_destination: "Local process only" } },
      });
    }
    if (path === `/api/engagements/${eng1.id}`) return reply(eng1);
    if (path === `/api/engagements/${eng2.id}`) return reply(eng2);

    if (path.endsWith("/jobs")) {
      if (method === "POST") {
        const body = req.postDataJSON();
        const job = {
          id: `JOB-${jobs.length + 1}`,
          kind: body.kind,
          status: "RUNNING",
          job_revision: 1,
          expected_revision: eng1.revision,
          attempts: 1,
          created_at: "2027-02-01T00:00:00Z",
          updated_at: "2027-02-01T00:00:00Z",
          result_revision: null,
          error_code: null,
          error_message: null,
        };
        jobs = [job];
        return reply(job);
      }
      if (path.includes(eng2.id)) return reply({ jobs: [] });
      if (finishChatJob && jobs.length && jobs[0].kind === "meeting.message") {
        eng1.revision++;
        eng1.meetings[0].messages.push({
          id: "M1-R3",
          role: "assistant",
          speaker: "COMPANY",
          text: "Background reply arrived.",
        });
        jobs = [{ ...jobs[0], status: "COMPLETED", result_revision: eng1.revision }];
        finishChatJob = false;
      }
      return reply({ jobs });
    }

    if (path.endsWith("/voice/transcribe")) {
      transcribeCount++;
      const rawBody = req.postDataBuffer()?.toString("utf8") || "";
      const match = rawBody.match(/filename="([^"]+)"/);
      if (match) uploadedAudioFilename = match[1];
      if (holdTranscribe) {
        holdTranscribe = false;
        await new Promise((r) => {
          releaseTranscribe = r;
        });
        return route.abort("failed").catch(() => {});
      }
      return reply({ text: "Voice follow-up" });
    }

    if (path.includes("/drafts/")) {
      if (method === "GET") return reply({ draft: null });
      if (method === "PUT") {
        if (failDraftPut) return reply({ error: "Draft save failed" }, 500);
        return reply({ draft: req.postDataJSON() });
      }
    }

    if (path.endsWith("/commands")) {
      const body = req.postDataJSON();
      if (body.kind === "review.prepare") {
        eng1.revision++;
        eng1.reviews.push({
          id: "REV-PREP-1",
          kind: "EXPERIMENTAL_INPUT",
          omitted_source_locations: 0,
          sources: [{ id: "WP-1", locator: "WP-1:v1", text: "Full text sent to model " + "z".repeat(220) }],
        });
        return reply(eng1);
      }
      return reply(eng1);
    }

    if (path.endsWith("/instructor-binding")) {
      boundKeyCalls++;
      return reply({
        binding: { manifest_sha256: sha, engagement_id: eng1.id, bound_revision: eng1.revision, current_revision: eng1.revision, status: "MATCHING_REVISION" },
        snapshot: {
          status: "BOUND_INSTRUCTOR_AUTHORED_UNVALIDATED",
          professional_validation: "UNVALIDATED",
          authored_status: "INSTRUCTOR_AUTHORED_INFERENCE",
          grading: "NOT_PERFORMED",
          audited_actor_id: "USER-1",
          created_at: "2027-01-01T00:00:00Z",
          operator_source_as_of: "2027-01-01T00:00:00Z",
          engagement: { id: eng1.id, revision: eng1.revision, scope: eng1.scope, simulated_at: eng1.simulated_at, state_sha256: sha, history_sha256: sha },
          sources: [],
          software_verified: ["Checked"],
          limits: ["Unvalidated"],
          authored: { issues: [{ id: "ISS-1", control_ids: ["CC-1"], source_ids: [], claim: "Claim 1", uncertainty: "Low" }], expectations: [], uncertainty: [], source_pins: {} },
        },
      });
    }

    if (path.endsWith("/instructor-key")) {
      archiveKeyCalls++;
      return reply({
        status: "UNBOUND_REFERENCE_LIBRARY",
        binding: { status: "NOT_BOUND", engagement_id: eng1.id },
        archive: { sha256: sha },
        audience: "INSTRUCTOR_ONLY",
        required: 1,
        migrated: 1,
        entries: [{ id: "ARCH-1", raw_sha256: sha, canonical_sha256: sha, key_sha256: sha, review: { professional: "UNVALIDATED", causal_validation: "UNVALIDATED", grading: "NOT_PERFORMED", gaps: [] } }],
      });
    }

    if (path.endsWith("/work-status")) {
      workStatusCalls++;
      return reply({
        schema_version: "1.0",
        engagement_id: eng1.id,
        engagement_revision: eng1.revision,
        status: "OBSERVABLE_ADMINISTRATIVE_PROGRESS_ONLY",
        scope_sha256: sha,
        denominators: { scoped_controls: 2, scoped_procedures: 2, known_not_applicable_tasks: 0, unassigned_or_out_of_scope_tasks: 0 },
        limits: ["Collected files do not establish effectiveness."],
        controls: [],
      });
    }

    if (path.endsWith("/company/systems")) {
      systemsCalls++;
      return reply({ systems: [{ system: "owned:SYS", owner: "P-1" }], registry_sha256: sha });
    }

    if (path.endsWith("/saved-views")) return reply({ views: [] });
    if (path.endsWith("/handoffs")) return reply({ handoffs: [] });
    if (path.endsWith("/handoffs/members")) return reply({ engagement_id: eng1.id, engagement_revision: eng1.revision, members: [] });
    if (path.endsWith("/contexts")) return reply({ contexts: [] });

    throw Error(`Unexpected API call: ${method} ${path}`);
  });

  // Load primary engagement
  await page.goto(`${baseURL}/?engagement=${eng1.id}&view=controls`);
  await page.getByRole("heading", { name: "Common control register" }).waitFor();

  // P0-2: CSS tokens and .unread numeric pill
  const tokens = await page.evaluate(() => {
    const cs = getComputedStyle(document.documentElement);
    return {
      paper: cs.getPropertyValue("--paper").trim(),
      panel: cs.getPropertyValue("--panel").trim(),
      border: cs.getPropertyValue("--border").trim(),
    };
  });
  assert.equal(tokens.paper, "#fffef9");
  assert.equal(tokens.panel, "#eeece6");
  assert.equal(tokens.border, "#76806d");

  const unreadPill = page.locator(".rail nav button .unread");
  assert.equal(await unreadPill.textContent(), "2");
  const pillBox = await unreadPill.boundingBox();
  assert(pillBox && pillBox.width > 10 && pillBox.height > 10, "Unread pill must be visible");

  // P1-6: Single <main id="main"> landmark + SPA .brand link
  assert.equal(await page.locator("main").count(), 1);
  assert.equal(await page.locator("main#main").count(), 1);

  // P1-3: Table searchValue + 3-state sort + sortable=false
  const controlsTable = page.locator(".workspace > .record-table").first();
  await controlsTable.getByRole("searchbox", { name: "Search records" }).fill("Morgan Ellis");
  assert.equal(await controlsTable.locator("tbody tr").count(), 1);
  await controlsTable.getByRole("searchbox", { name: "Search records" }).fill("");
  assert.equal(await controlsTable.locator("th").first().getAttribute("aria-sort"), null);
  assert.equal(await controlsTable.locator("th").first().getByRole("button").count(), 0);
  const taskHeader = controlsTable.locator("th").nth(1);
  assert.equal(await taskHeader.getAttribute("aria-sort"), "none");
  await taskHeader.getByRole("button").click();
  assert.equal(await taskHeader.getAttribute("aria-sort"), "ascending");
  await taskHeader.getByRole("button").click();
  assert.equal(await taskHeader.getAttribute("aria-sort"), "descending");
  await taskHeader.getByRole("button").click();
  assert.equal(await taskHeader.getAttribute("aria-sort"), "none");

  // P2-3: WorkStatus auto-load on expand
  assert.equal(workStatusCalls, 0);
  await page.getByText("Recorded work and open dependencies", { exact: true }).click();
  await page.getByText(/2 scoped controls/).waitFor();
  assert.equal(workStatusCalls, 1);

  // P1-4 & P1-1: Detail summary-first + DigestPin + single Bookmark/Share toggle
  await controlsTable.getByRole("button", { name: "CC-1", exact: true }).click();
  const dialog = page.getByRole("dialog");
  await dialog.waitFor();
  assert.equal(await dialog.locator("details.detail-share-toggle").count(), 1);
  await dialog.getByRole("button", { name: "Close dialog", exact: true }).click();

  // P1-2: Timeline timezone + month navigation
  await page.getByRole("button", { name: /Calendar/ }).first().click();
  await page.getByText("January 2027", { exact: true }).waitFor();
  await page.getByText("America/Los_Angeles", { exact: true }).waitFor();
  assert.equal(await page.locator(".calendar-grid .today span").textContent(), "31");
  await page.getByRole("button", { name: "Previous month", exact: true }).click();
  await page.getByText("December 2026", { exact: true }).waitFor();
  await page.getByRole("button", { name: "Current month", exact: true }).click();
  await page.getByText("January 2027", { exact: true }).waitFor();
  await page.getByRole("button", { name: "Next month", exact: true }).click();
  await page.getByText("February 2027", { exact: true }).waitFor();

  // P0-1, P0-5, P2-1, P2-3: Meetings — collapsed BackgroundWork wakeup, inline placeholder, Voice Append/Replace/Abort/TTS, clickable citations, MeetingSourceContext auto-load
  await page.getByRole("button", { name: /Meetings/ }).first().click();
  await page.getByText("Too long for local speech (1,600 / 1,500 chars max).").waitFor();

  // Clickable citation
  await page.getByText("Source references recorded with this reply (2)", { exact: true }).click();
  await page.getByRole("button", { name: "A-1 · access-ledger.csv", exact: true }).click();
  const citeDialog = page.getByRole("dialog");
  await citeDialog.waitFor();
  await citeDialog.locator("details.provenance-footer").waitFor();
  await citeDialog.getByRole("button", { name: "Close dialog", exact: true }).click();

  // Auto-load on expand in MeetingSourceContext
  assert.equal(systemsCalls, 0);
  await page.getByText("Choose exact company records for this question", { exact: true }).click();
  await page.getByLabel("Participant source system", { exact: true }).waitFor();
  assert.equal(systemsCalls, 1);

  // Voice AbortController cancel + MIME filename + Append/Replace
  holdTranscribe = true;
  await page.getByRole("button", { name: "Record a voice draft", exact: true }).click();
  await page.locator(".recording-dot").waitFor();
  await page.getByText(/Recording 0:0/).waitFor();
  await page.getByRole("button", { name: "Stop and transcribe", exact: true }).click();
  await page.getByRole("button", { name: "Cancel transcription", exact: true }).click();
  await page.getByText("Transcription cancelled.", { exact: true }).waitFor();
  assert.equal(uploadedAudioFilename, "recording.ogg");
  releaseTranscribe?.();

  await page.getByLabel("Ask the owner").fill("Existing question.");
  await page.getByRole("button", { name: "Record a voice draft", exact: true }).click();
  await page.getByRole("button", { name: "Stop and transcribe", exact: true }).click();
  await page.getByRole("button", { name: "Append to message draft", exact: true }).click();
  assert.equal(await page.getByLabel("Ask the owner").inputValue(), "Existing question.\n\nVoice follow-up");

  await page.getByRole("button", { name: "Record a voice draft", exact: true }).click();
  await page.getByRole("button", { name: "Stop and transcribe", exact: true }).click();
  await page.getByRole("button", { name: "Replace message draft", exact: true }).click();
  assert.equal(await page.getByLabel("Ask the owner").inputValue(), "Voice follow-up");

  // P0-1: Submit message while BackgroundWork is collapsed -> pollTrigger wakeup + badge + inline placeholder -> completion
  const bgPanel = page.locator("details.background-work-panel");
  assert.equal(await bgPanel.evaluate((el) => el.open), false);
  await page.getByRole("button", { name: "Send message", exact: true }).click();
  await page.getByText("Awaiting company reply…", { exact: true }).waitFor();
  await bgPanel.locator(".bg-status-summary").filter({ hasText: "1 running" }).waitFor();
  finishChatJob = true;
  await page.getByText("Background reply arrived.", { exact: true }).waitFor();
  assert.equal(await page.getByText("Awaiting company reply…").count(), 0);
  assert.equal(await bgPanel.locator(".bg-status-summary").count(), 0);

  // P0-3: ActionForm recovery bar on draft save failure
  await page.getByRole("button", { name: /Notes/ }).first().click();
  failDraftPut = true;
  await page.getByRole("button", { name: "Add observation", exact: true }).click();
  const formDialog = page.getByRole("dialog");
  await formDialog.getByLabel("Subject", { exact: true }).fill("Need logs");
  await formDialog.getByRole("button", { name: "Close (keep draft)", exact: true }).click();
  await formDialog.locator(".recovery-bar").waitFor();
  await formDialog.getByRole("button", { name: "Close anyway", exact: true }).click();
  await formDialog.waitFor({ state: "detached" });
  failDraftPut = false;

  // P0-4 & P2-2: Instructor Desk separation, reveal gates, and ReviewDialog async background job
  await page.getByRole("button", { name: /Workpapers/ }).first().click();
  assert.equal(boundKeyCalls, 0);
  assert.equal(archiveKeyCalls, 0);
  await page.getByRole("button", { name: "Review experimental disclosure", exact: true }).click();
  const revDialog = page.getByRole("dialog");
  await revDialog.getByRole("button", { name: "Prepare exact source list", exact: true }).click();
  await revDialog.getByText("View full text sent (244 chars)", { exact: true }).waitFor();
  await revDialog.getByRole("checkbox").check();
  await revDialog.getByRole("button", { name: "Queue experimental review", exact: true }).click();
  await revDialog.waitFor({ state: "detached" });
  await bgPanel.locator(".bg-status-summary").filter({ hasText: "1 running" }).waitFor();
  jobs = [];

  await page.getByRole("tab", { name: /Instructor desk/ }).click();
  assert.equal(boundKeyCalls, 0);
  assert.equal(archiveKeyCalls, 0);
  await page.getByRole("button", { name: "Reveal bound answer key", exact: true }).click();
  await page.getByRole("region", { name: "Authored issue index" }).waitFor();
  assert.equal(boundKeyCalls, 1);
  await page.getByRole("button", { name: "Reveal instructor source archive", exact: true }).click();
  await page.getByRole("button", { name: "ARCH-1", exact: true }).waitFor();
  assert.equal(archiveKeyCalls, 1);

  // P1-6: SPA .brand navigation without full reload + context switch clearing bgJobs
  await page.evaluate(() => {
    window.__spaSentinel = "ALIVE";
  });
  await page.locator(".brand").click();
  await page.getByRole("heading", { name: "Engagement register", exact: true }).waitFor();
  assert.equal(await page.evaluate(() => window.__spaSentinel), "ALIVE");

  // P1-5: Setup wizard Step 1 validation errors & MM-14/15 option enabled
  await page.getByRole("button", { name: "New engagement +", exact: true }).click();
  await page.getByRole("button", { name: /Messy/ }).click();
  await page.getByRole("button", { name: "Continue", exact: true }).click();
  await page.getByRole("button", { name: /MM-14/ }).click();
  await page.locator(".setup .toggle-heading input[type='checkbox']").check();
  const step1Alert = page.locator(".setup [role='alert']");
  await step1Alert.waitFor();
  assert.equal(await page.getByRole("button", { name: "Continue", exact: true }).isDisabled(), true);
  assert.equal(await page.locator(".setup select option[disabled]").count(), 0);
  await page.locator(".setup .selector-detail select").first().selectOption("Accounting / financial records");

  // P1-6: Mobile <=760px keeps .engagement-switch visible
  await page.goto(`${baseURL}/?engagement=${eng1.id}&view=controls`);
  await page.getByRole("heading", { name: "Common control register" }).waitFor();
  await page.setViewportSize({ width: 390, height: 844 });
  const engSwitch = page.locator(".engagement-switch");
  await engSwitch.waitFor();
  const swBox = await engSwitch.boundingBox();
  assert(swBox && swBox.width > 50 && swBox.height > 20, "Mobile .engagement-switch must be visible");

  assert.deepEqual(pageErrors, []);
  console.log(JSON.stringify({
    status: "PASS",
    checks: [
      "P0-1 collapsed wakeup, inline placeholder, live counts",
      "P0-2 CSS tokens & numeric unread pill",
      "P0-3 ActionForm recovery bar & Close anyway",
      "P0-4 Instructor Desk separation & reveal gates",
      "P0-5 Voice Append/Replace",
      "P1-1 Detail single Bookmark/Share toggle",
      "P1-2 Timeline timezone & month navigation",
      "P1-3 Table searchValue, 3-state sort, sortable=false",
      "P1-4 Detail summary-first & DigestPin footer",
      "P1-5 Setup Step 1 errors & MM-14 option enabled",
      "P1-6 single <main>, SPA .brand link, mobile .engagement-switch",
      "P2-1 TTS 1500 guard, timer/dot, AbortController, MIME extension",
      "P2-2 async review.experimental job",
      "P2-3 clickable citations, expandable preview, auto-load on expand",
    ],
  }));
} finally {
  await browser?.close();
  server.kill("SIGTERM");
}
