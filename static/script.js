const API_BASE = window.location.origin;

let allCandidates = [];
let roles = {};

document.addEventListener("DOMContentLoaded", () => {
  loadRoles();
  loadCandidates();

  document.getElementById("searchInput").addEventListener("input", applyFilters);
  document.getElementById("roleFilter").addEventListener("change", applyFilters);
  document.getElementById("decisionFilter").addEventListener("change", applyFilters);
  document.getElementById("sortFilter").addEventListener("change", applyFilters);
});

async function loadRoles() {
  try {
    const res = await fetch(`${API_BASE}/roles`);
    const data = await res.json();
    roles = data.roles || {};
    const select = document.getElementById("roleFilter");
    for (const [key, role] of Object.entries(roles)) {
      const opt = document.createElement("option");
      opt.value = key;
      opt.textContent = role.title;
      select.appendChild(opt);
    }
  } catch (err) {
    console.error("Failed to load roles:", err);
  }
}

async function loadCandidates() {
  const container = document.getElementById("candidatesContainer");
  container.innerHTML = `<div class="loading"><div class="spinner"></div><p>Loading candidates...</p></div>`;

  try {
    const res = await fetch(`${API_BASE}/candidates`);
    const data = await res.json();
    allCandidates = (data.candidates || []).filter(c => c.status === "processed");
    updateStats();
    applyFilters();
  } catch (err) {
    console.error("Failed to load candidates:", err);
    container.innerHTML = `<div class="empty-state"><div class="icon">&#9888;</div><h2>Failed to Load</h2><p>Could not connect to the server. Make sure the API is running.</p></div>`;
  }
}

function updateStats() {
  document.getElementById("statTotal").textContent = allCandidates.length;
  document.getElementById("statShortlisted").textContent = allCandidates.filter(c => c.decision === "shortlisted").length;
  document.getElementById("statRejected").textContent = allCandidates.filter(c => c.decision === "rejected").length;
  document.getElementById("statPending").textContent = allCandidates.filter(c => !c.decision || c.decision === "pending").length;
}

function applyFilters() {
  const search = document.getElementById("searchInput").value.toLowerCase().trim();
  const roleFilter = document.getElementById("roleFilter").value;
  const decisionFilter = document.getElementById("decisionFilter").value;
  const sortFilter = document.getElementById("sortFilter").value;

  let filtered = allCandidates.filter(c => {
    if (roleFilter && c.role !== roleFilter) return false;
    if (decisionFilter) {
      const d = c.decision || "pending";
      if (d !== decisionFilter) return false;
    }
    if (search) {
      const name = (c.candidate?.name || "").toLowerCase();
      const email = (c.email || "").toLowerCase();
      const role = (c.role || "").toLowerCase();
      const skills = (c.parsed_resume?.skills || []).join(" ").toLowerCase();
      if (!name.includes(search) && !email.includes(search) && !role.includes(search) && !skills.includes(search)) {
        return false;
      }
    }
    return true;
  });

  filtered.sort((a, b) => {
    switch (sortFilter) {
      case "score_asc": return (a.overall_score || 0) - (b.overall_score || 0);
      case "name_asc": return (a.candidate?.name || "").localeCompare(b.candidate?.name || "");
      case "name_desc": return (b.candidate?.name || "").localeCompare(a.candidate?.name || "");
      default: return (b.overall_score || 0) - (a.overall_score || 0);
    }
  });

  renderCandidates(filtered);
}

function renderCandidates(candidates) {
  const container = document.getElementById("candidatesContainer");

  if (candidates.length === 0) {
    container.innerHTML = `<div class="empty-state"><div class="icon">&#128203;</div><h2>No Candidates Found</h2><p>No candidates match your current filters. Try adjusting your search or filters.</p></div>`;
    return;
  }

  let html = `<div class="cards-grid">`;
  for (const c of candidates) {
    html += buildCard(c);
  }
  html += `</div>`;
  container.innerHTML = html;
}

function buildCard(c) {
  const name = c.candidate?.name || "Unknown";
  const email = c.email || c.candidate?.email || "";
  const role = roles[c.role]?.title || c.role || "Unknown Role";
  const score = c.overall_score || 0;
  const decision = c.decision || "pending";

  const scoreClass = score >= 70 ? "score-high" : score >= 40 ? "score-mid" : "score-low";

  const skills = (c.parsed_resume?.skills || []).slice(0, 6);
  const missingSkills = (c.missing_skills || []).slice(0, 3);

  const decisionBadge = `<span class="decision-badge decision-${decision}">${decision}</span>`;

  const isPending = decision === "pending";

  return `
    <div class="card">
      <div class="card-header">
        <div class="candidate-info">
          <div class="candidate-name">${escapeHtml(name)}</div>
          <div class="candidate-role">${escapeHtml(role)}</div>
          <div class="candidate-email">${escapeHtml(email)}</div>
        </div>
        <div class="score-circle ${scoreClass}" style="--score-pct: ${score}">
          ${score}
        </div>
      </div>
      <div class="card-body">
        <div class="score-breakdown">
          <div class="score-item">
            <span class="score-item-label">Skills</span>
            <span class="score-item-value">${c.skills_score || 0}/35</span>
          </div>
          <div class="score-item">
            <span class="score-item-label">Experience</span>
            <span class="score-item-value">${c.experience_score || 0}/25</span>
          </div>
          <div class="score-item">
            <span class="score-item-label">Education</span>
            <span class="score-item-value">${c.education_score || 0}/25</span>
          </div>
          <div class="score-item">
            <span class="score-item-label">Certifications</span>
            <span class="score-item-value">${c.certification_score || 0}/15</span>
          </div>
        </div>
        <div class="skills-row">
          ${skills.map(s => `<span class="skill-tag">${escapeHtml(s)}</span>`).join("")}
          ${missingSkills.map(s => `<span class="skill-tag missing">${escapeHtml(s)}</span>`).join("")}
        </div>
      </div>
      <div class="card-footer">
        ${decisionBadge}
        <span class="spacer"></span>
        <button class="btn btn-view" onclick="viewCandidate('${c.id}')">View</button>
        ${isPending ? `
          <button class="btn btn-shortlist" onclick="shortlistCandidate('${c.id}', event)">Shortlist</button>
          <button class="btn btn-reject" onclick="rejectCandidate('${c.id}', event)">Reject</button>
        ` : ""}
      </div>
    </div>
  `;
}

async function viewCandidate(id) {
  const c = allCandidates.find(x => x.id === id);
  if (!c) return;

  const parsed = c.parsed_resume || {};
  const name = c.candidate?.name || "Unknown";
  const email = c.email || c.candidate?.email || "";
  const phone = c.candidate?.phone || "";
  const role = roles[c.role]?.title || c.role || "Unknown Role";
  const score = c.overall_score || 0;
  const decision = c.decision || "pending";
  const scoreClass = score >= 70 ? "score-high" : score >= 40 ? "score-mid" : "score-low";
  const isPending = decision === "pending";

  let html = `
    <div class="modal-header">
      <div>
        <div class="candidate-name">${escapeHtml(name)}</div>
        <div class="candidate-role">${escapeHtml(role)}</div>
        <div class="candidate-email">${escapeHtml(email)}${phone ? " | " + escapeHtml(phone) : ""}</div>
      </div>
      <div class="score-circle ${scoreClass}" style="--score-pct: ${score}; width:70px; height:70px; font-size:24px;">
        ${score}
      </div>
    </div>

    <div class="modal-section">
      <h3>Score Breakdown</h3>
      <div class="score-bars">
        <div class="score-bar-row">
          <span class="score-bar-label">Skills</span>
          <div class="score-bar-track"><div class="score-bar-fill skills" style="width: ${((c.skills_score || 0) / 35) * 100}%"></div></div>
          <span class="score-bar-value">${c.skills_score || 0}/35</span>
        </div>
        <div class="score-bar-row">
          <span class="score-bar-label">Experience</span>
          <div class="score-bar-track"><div class="score-bar-fill experience" style="width: ${((c.experience_score || 0) / 25) * 100}%"></div></div>
          <span class="score-bar-value">${c.experience_score || 0}/25</span>
        </div>
        <div class="score-bar-row">
          <span class="score-bar-label">Education</span>
          <div class="score-bar-track"><div class="score-bar-fill education" style="width: ${((c.education_score || 0) / 25) * 100}%"></div></div>
          <span class="score-bar-value">${c.education_score || 0}/25</span>
        </div>
        <div class="score-bar-row">
          <span class="score-bar-label">Certifications</span>
          <div class="score-bar-track"><div class="score-bar-fill certification" style="width: ${((c.certification_score || 0) / 15) * 100}%"></div></div>
          <span class="score-bar-value">${c.certification_score || 0}/15</span>
        </div>
      </div>
    </div>
  `;

  if (c.summary) {
    html += `
      <div class="modal-section">
        <h3>Summary</h3>
        <div class="summary-text">${escapeHtml(c.summary)}</div>
      </div>
    `;
  }

  const skills = parsed.skills || [];
  const missingSkills = c.missing_skills || [];
  const strengths = c.strengths || [];
  if (skills.length || missingSkills.length || strengths.length) {
    html += `<div class="modal-section"><h3>Skills & Strengths</h3>`;
    if (skills.length) {
      html += `<div style="margin-bottom:10px"><div style="font-size:12px;color:var(--text-muted);margin-bottom:6px">Skills</div><div class="skills-row">${skills.map(s => `<span class="skill-tag">${escapeHtml(s)}</span>`).join("")}</div></div>`;
    }
    if (missingSkills.length) {
      html += `<div style="margin-bottom:10px"><div style="font-size:12px;color:var(--text-muted);margin-bottom:6px">Missing Skills</div><div class="skills-row">${missingSkills.map(s => `<span class="skill-tag missing">${escapeHtml(s)}</span>`).join("")}</div></div>`;
    }
    if (strengths.length) {
      html += `<div><div style="font-size:12px;color:var(--text-muted);margin-bottom:6px">Strengths</div><div class="strengths-list">${strengths.map(s => `<span class="strength-tag">${escapeHtml(s)}</span>`).join("")}</div></div>`;
    }
    html += `</div>`;
  }

  const education = parsed.education || [];
  if (education.length) {
    html += `<div class="modal-section"><h3>Education</h3>`;
    for (const edu of education) {
      if (typeof edu === "string") {
        html += `<div class="education-item"><h4>${escapeHtml(edu)}</h4></div>`;
      } else {
        const marks = [];
        if (edu.cgpa) marks.push(`CGPA: ${edu.cgpa}`);
        if (edu.sgpa) marks.push(`SGPA: ${edu.sgpa}`);
        if (edu.spi) marks.push(`SPI: ${edu.spi}`);
        if (edu.cpi) marks.push(`CPI: ${edu.cpi}`);
        if (edu.gpa) marks.push(`GPA: ${edu.gpa}`);
        if (edu.percentage) marks.push(`${edu.percentage}%`);

        html += `
          <div class="education-item">
            <h4>${escapeHtml(edu.degree || "Degree not specified")}</h4>
            <div class="meta">${escapeHtml(edu.institution || "")}${edu.year ? " | " + escapeHtml(edu.year) : ""}</div>
            ${marks.length ? `<div class="education-marks">${marks.map(m => `<span class="mark-badge">${escapeHtml(m)}</span>`).join("")}</div>` : ""}
          </div>
        `;
      }
    }
    html += `</div>`;
  }

  const experience = parsed.experience || [];
  if (experience.length) {
    html += `<div class="modal-section"><h3>Experience</h3>`;
    for (const exp of experience) {
      if (typeof exp === "string") {
        html += `<div class="experience-item"><h4>${escapeHtml(exp)}</h4></div>`;
      } else {
        html += `
          <div class="experience-item">
            <h4>${escapeHtml(exp.role || "Role not specified")}</h4>
            <div class="meta">${escapeHtml(exp.company || "")}${exp.duration ? " | " + escapeHtml(exp.duration) : ""}</div>
          </div>
        `;
      }
    }
    html += `</div>`;
  }

  const projects = parsed.projects || [];
  if (projects.length) {
    html += `<div class="modal-section"><h3>Projects</h3>`;
    for (const proj of projects) {
      if (typeof proj === "string") {
        html += `<div class="project-item"><h4>${escapeHtml(proj)}</h4></div>`;
      } else {
        const techs = proj.technologies || [];
        html += `
          <div class="project-item">
            <h4>${escapeHtml(proj.name || "Untitled Project")}</h4>
            ${proj.description ? `<div class="description">${escapeHtml(proj.description)}</div>` : ""}
            ${techs.length ? `<div class="project-tech-tags">${techs.map(t => `<span class="project-tech-tag">${escapeHtml(t)}</span>`).join("")}</div>` : ""}
          </div>
        `;
      }
    }
    html += `</div>`;
  }

  const certifications = parsed.certifications || [];
  if (certifications.length) {
    html += `<div class="modal-section"><h3>Certifications</h3><div class="cert-list">${certifications.map(c => `<span class="cert-tag">${escapeHtml(c)}</span>`).join("")}</div></div>`;
  }

  html += `
    <div class="modal-actions">
      <span class="decision-badge decision-${decision}" style="margin-right:auto">${decision.toUpperCase()}</span>
      ${isPending ? `
        <button class="btn btn-shortlist" onclick="shortlistCandidate('${c.id}', event)">Shortlist</button>
        <button class="btn btn-reject" onclick="rejectCandidate('${c.id}', event)">Reject</button>
      ` : ""}
    </div>
  `;

  document.getElementById("modalContent").innerHTML = html;
  document.getElementById("modalOverlay").classList.add("active");
  document.body.style.overflow = "hidden";
}

function closeModal(event) {
  if (event && event.target !== document.getElementById("modalOverlay")) return;
  document.getElementById("modalOverlay").classList.remove("active");
  document.body.style.overflow = "";
}

document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") closeModal();
});

async function shortlistCandidate(id, event) {
  if (event) event.stopPropagation();
  const btn = event?.target;
  if (btn) btn.disabled = true;

  try {
    const res = await fetch(`${API_BASE}/candidate/${id}/shortlist`, { method: "POST" });
    if (!res.ok) {
      const err = await res.json();
      throw new Error(err.detail || "Failed to shortlist");
    }
    const data = await res.json();
    const emailStatus = data.email_result?.status || "";
    if (emailStatus === "sent") {
      showToast("Candidate shortlisted! Email sent successfully.", "success");
    } else if (emailStatus === "skipped") {
      showToast("Candidate shortlisted but no email address found.", "info");
    } else {
      showToast("Candidate shortlisted!", "success");
    }
    const c = allCandidates.find(x => x.id === id);
    if (c) {
      c.decision = "shortlisted";
      c.email_sent = true;
    }
    updateStats();
    applyFilters();
    closeModal();
  } catch (err) {
    showToast(err.message, "error");
    if (btn) btn.disabled = false;
  }
}

async function rejectCandidate(id, event) {
  if (event) event.stopPropagation();
  const btn = event?.target;
  if (btn) btn.disabled = true;

  try {
    const res = await fetch(`${API_BASE}/candidate/${id}/reject`, { method: "POST" });
    if (!res.ok) {
      const err = await res.json();
      throw new Error(err.detail || "Failed to reject");
    }
    const data = await res.json();
    const emailStatus = data.email_result?.status || "";
    if (emailStatus === "sent") {
      showToast("Candidate rejected. Rejection email sent.", "info");
    } else if (emailStatus === "skipped") {
      showToast("Candidate rejected but no email address found.", "info");
    } else {
      showToast("Candidate rejected.", "info");
    }
    const c = allCandidates.find(x => x.id === id);
    if (c) {
      c.decision = "rejected";
      c.email_sent = true;
    }
    updateStats();
    applyFilters();
    closeModal();
  } catch (err) {
    showToast(err.message, "error");
    if (btn) btn.disabled = false;
  }
}

function showToast(message, type = "info") {
  const container = document.getElementById("toastContainer");
  const toast = document.createElement("div");
  toast.className = `toast toast-${type}`;
  toast.textContent = message;
  container.appendChild(toast);
  setTimeout(() => {
    toast.style.opacity = "0";
    toast.style.transform = "translateX(100%)";
    toast.style.transition = "all 0.3s ease";
    setTimeout(() => toast.remove(), 300);
  }, 3500);
}

function escapeHtml(text) {
  const div = document.createElement("div");
  div.textContent = text;
  return div.innerHTML;
}
