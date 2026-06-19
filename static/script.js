const API_BASE = window.location.origin;

let allCandidates = [];
let filteredCandidates = [];
let roles = {};
let currentPage = 1;
const PAGE_SIZE = 15;

document.addEventListener("DOMContentLoaded", () => {
  loadRoles();
  loadCandidates();

  document.getElementById("searchInput").addEventListener("input", resetAndFilter);
  document.getElementById("roleFilter").addEventListener("change", resetAndFilter);
  document.getElementById("decisionFilter").addEventListener("change", resetAndFilter);
  document.getElementById("scoreFilter").addEventListener("change", resetAndFilter);
  document.getElementById("sortFilter").addEventListener("change", applyFilters);
});

function resetAndFilter() {
  currentPage = 1;
  applyFilters();
}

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
  document.getElementById("loading").style.display = "flex";
  document.getElementById("tableWrap").style.display = "none";
  document.getElementById("emptyState").style.display = "none";
  document.getElementById("pagination").innerHTML = "";

  try {
    const res = await fetch(`${API_BASE}/candidates`);
    const data = await res.json();
    allCandidates = (data.candidates || []).filter(c => c.status === "processed");
    updateStats();
    applyFilters();
  } catch (err) {
    console.error("Failed to load candidates:", err);
    document.getElementById("loading").style.display = "none";
    document.getElementById("emptyState").style.display = "block";
    document.getElementById("emptyState").innerHTML = `<div class="icon">&#9888;</div><h2>Failed to Load</h2><p>Could not connect to the server. Make sure the API is running.</p>`;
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
  const scoreFilter = parseInt(document.getElementById("scoreFilter").value) || 0;
  const sortFilter = document.getElementById("sortFilter").value;

  filteredCandidates = allCandidates.filter(c => {
    if (roleFilter && c.role !== roleFilter) return false;
    if (decisionFilter) {
      const d = c.decision || "pending";
      if (d !== decisionFilter) return false;
    }
    if (scoreFilter > 0 && (c.overall_score || 0) < scoreFilter) return false;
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

  filteredCandidates.sort((a, b) => {
    switch (sortFilter) {
      case "oldest": return new Date(a.timestamp || 0) - new Date(b.timestamp || 0);
      case "score_desc": return (b.overall_score || 0) - (a.overall_score || 0);
      case "score_asc": return (a.overall_score || 0) - (b.overall_score || 0);
      case "name_asc": return (a.candidate?.name || "").localeCompare(b.candidate?.name || "");
      case "name_desc": return (b.candidate?.name || "").localeCompare(a.candidate?.name || "");
      default: return new Date(b.timestamp || 0) - new Date(a.timestamp || 0);
    }
  });

  updateSortIndicators(sortFilter);
  renderTable();
  renderPagination();
}

function updateSortIndicators(sortFilter) {
  document.querySelectorAll(".ats-table thead th.sortable").forEach(th => {
    th.classList.remove("sort-asc", "sort-desc");
  });
  const nameHeader = document.querySelector('th[data-sort="name"]');
  const scoreHeader = document.querySelector('th[data-sort="score"]');
  if (sortFilter === "name_asc" && nameHeader) nameHeader.classList.add("sort-asc");
  if (sortFilter === "name_desc" && nameHeader) nameHeader.classList.add("sort-desc");
  if (sortFilter === "score_asc" && scoreHeader) scoreHeader.classList.add("sort-asc");
  if (sortFilter === "score_desc" && scoreHeader) scoreHeader.classList.add("sort-desc");
}

document.addEventListener("click", (e) => {
  const th = e.target.closest("th.sortable");
  if (!th) return;
  const sort = th.dataset.sort;
  const select = document.getElementById("sortFilter");
  if (sort === "score") {
    select.value = select.value === "score_desc" ? "score_asc" : "score_desc";
  } else if (sort === "name") {
    select.value = select.value === "name_asc" ? "name_desc" : "name_asc";
  }
  applyFilters();
});

function renderTable() {
  const loading = document.getElementById("loading");
  const tableWrap = document.getElementById("tableWrap");
  const emptyState = document.getElementById("emptyState");
  const tbody = document.getElementById("candidatesBody");

  loading.style.display = "none";

  if (filteredCandidates.length === 0) {
    tableWrap.style.display = "none";
    emptyState.style.display = "block";
    emptyState.innerHTML = `<div class="icon">&#128203;</div><h2>No Candidates Found</h2><p>No candidates match your current filters. Try adjusting your search or filters.</p>`;
    return;
  }

  emptyState.style.display = "none";
  tableWrap.style.display = "block";

  const totalPages = Math.ceil(filteredCandidates.length / PAGE_SIZE);
  if (currentPage > totalPages) currentPage = totalPages;
  const start = (currentPage - 1) * PAGE_SIZE;
  const pageItems = filteredCandidates.slice(start, start + PAGE_SIZE);

  let html = "";
  pageItems.forEach((c, i) => {
    html += buildRow(c, start + i + 1);
  });

  tbody.innerHTML = html;
}

function buildRow(c, rowNum) {
  const name = c.candidate?.name || "Unknown";
  const email = c.email || c.candidate?.email || "";
  const role = roles[c.role]?.title || c.role || "Unknown Role";
  const score = c.overall_score || 0;
  const decision = c.decision || "pending";
  const scoreClass = score >= 85 ? "score-high" : score >= 80 ? "score-mid" : "score-low";
  const isPending = decision === "pending";
  const projects = c.parsed_resume?.projects || [];
  const projectCount = projects.length;
  const detailRowId = `detail-${c.id}`;
  const totalCols = 11;

  let detailHtml = "";
  if (projectCount > 0) {
    let projCards = "";
    for (const proj of projects) {
      if (typeof proj === "string") {
        projCards += `<div class="detail-project-card"><h4>${escapeHtml(proj)}</h4></div>`;
      } else {
        const techs = proj.technologies || [];
        projCards += `
          <div class="detail-project-card">
            <h4>${escapeHtml(proj.name || "Untitled Project")}</h4>
            ${proj.description ? `<p class="detail-project-desc">${escapeHtml(proj.description)}</p>` : ""}
            ${techs.length ? `<div class="detail-project-techs">${techs.map(t => `<span class="project-tech-tag">${escapeHtml(t)}</span>`).join("")}</div>` : ""}
          </div>
        `;
      }
    }
    detailHtml = `
      <tr class="detail-row" id="${detailRowId}" style="display:none">
        <td colspan="${totalCols}">
          <div class="detail-dropdown">
            <div class="detail-dropdown-header">Projects (${projectCount})</div>
            <div class="detail-projects-grid">${projCards}</div>
          </div>
        </td>
      </tr>
    `;
  }

  return `
    <tr class="${projectCount > 0 ? "has-detail" : ""}">
      <td class="col-num">${rowNum}</td>
      <td class="col-name">
        <div class="candidate-cell">
          <span class="candidate-name">${escapeHtml(name)}</span>
          <span class="candidate-email">${escapeHtml(email)}</span>
        </div>
      </td>
      <td class="col-role"><span class="role-tag">${escapeHtml(role)}</span></td>
      <td class="col-score">
        <span class="score-badge ${scoreClass}">${score}</span>
      </td>
      <td class="col-skills sub-score">${c.skills_score || 0}<span style="color:var(--text-muted);font-weight:400">/35</span></td>
      <td class="col-exp sub-score">${c.experience_score || 0}<span style="color:var(--text-muted);font-weight:400">/25</span></td>
      <td class="col-edu sub-score">${c.education_score || 0}<span style="color:var(--text-muted);font-weight:400">/25</span></td>
      <td class="col-cert sub-score">${c.certification_score || 0}<span style="color:var(--text-muted);font-weight:400">/15</span></td>
      <td class="col-projects">
        ${projectCount > 0 ? `
          <button class="btn-expand" onclick="toggleDetail('${detailRowId}', this)" title="Show projects">
            <span class="expand-count">${projectCount}</span>
            <span class="expand-arrow">&#9662;</span>
          </button>
        ` : `<span class="no-projects">0</span>`}
      </td>
      <td class="col-status">
        <span class="decision-badge decision-${decision}">${decision}</span>
      </td>
      <td class="col-actions">
        <div class="action-group">
          <button class="btn btn-view" onclick="viewCandidate('${c.id}')">View</button>
          ${isPending ? `
            <button class="btn btn-shortlist" onclick="shortlistCandidate('${c.id}', event)">Shortlist</button>
            <button class="btn btn-reject" onclick="rejectCandidate('${c.id}', event)">Reject</button>
          ` : ""}
        </div>
      </td>
    </tr>
    ${detailHtml}
  `;
}

function toggleDetail(rowId, btn) {
  const row = document.getElementById(rowId);
  if (!row) return;
  const isOpen = row.style.display !== "none";
  row.style.display = isOpen ? "none" : "table-row";
  btn.classList.toggle("expanded", !isOpen);
}

function renderPagination() {
  const container = document.getElementById("pagination");
  const total = filteredCandidates.length;
  const totalPages = Math.ceil(total / PAGE_SIZE);

  if (totalPages <= 1) {
    container.innerHTML = total > 0 ? `<span class="page-info">Showing ${total} candidate${total !== 1 ? "s" : ""}</span>` : "";
    return;
  }

  const start = (currentPage - 1) * PAGE_SIZE + 1;
  const end = Math.min(currentPage * PAGE_SIZE, total);

  let html = `<span class="page-info">${start}-${end} of ${total}</span>`;
  html += `<button ${currentPage === 1 ? "disabled" : ""} onclick="goToPage(${currentPage - 1})">&#8249; Prev</button>`;

  const maxButtons = 7;
  let startPage = Math.max(1, currentPage - Math.floor(maxButtons / 2));
  let endPage = Math.min(totalPages, startPage + maxButtons - 1);
  if (endPage - startPage < maxButtons - 1) {
    startPage = Math.max(1, endPage - maxButtons + 1);
  }

  if (startPage > 1) {
    html += `<button onclick="goToPage(1)">1</button>`;
    if (startPage > 2) html += `<button disabled>...</button>`;
  }

  for (let p = startPage; p <= endPage; p++) {
    html += `<button class="${p === currentPage ? "active" : ""}" onclick="goToPage(${p})">${p}</button>`;
  }

  if (endPage < totalPages) {
    if (endPage < totalPages - 1) html += `<button disabled>...</button>`;
    html += `<button onclick="goToPage(${totalPages})">${totalPages}</button>`;
  }

  html += `<button ${currentPage === totalPages ? "disabled" : ""} onclick="goToPage(${currentPage + 1})">Next &#8250;</button>`;

  container.innerHTML = html;
}

function goToPage(page) {
  const totalPages = Math.ceil(filteredCandidates.length / PAGE_SIZE);
  if (page < 1 || page > totalPages) return;
  currentPage = page;
  renderTable();
  renderPagination();
  document.querySelector(".table-wrap")?.scrollIntoView({ behavior: "smooth", block: "start" });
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
  const scoreClass = score >= 85 ? "score-high" : score >= 80 ? "score-mid" : "score-low";
  const isPending = decision === "pending";

  let html = `
    <div class="modal-header">
      <div>
        <div class="candidate-name">${escapeHtml(name)}</div>
        <div class="candidate-role">${escapeHtml(role)}</div>
        <div class="candidate-email">${escapeHtml(email)}${phone ? " | " + escapeHtml(phone) : ""}</div>
      </div>
      <span class="score-badge ${scoreClass}" style="width:56px;height:56px;font-size:20px;">${score}</span>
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
    html += `<div class="modal-section"><h3>Certifications</h3><div class="cert-list">${certifications.map(ct => `<span class="cert-tag">${escapeHtml(ct)}</span>`).join("")}</div></div>`;
  }

  html += `
    <div class="modal-actions">
      <span class="decision-badge decision-${decision}">${decision.toUpperCase()}</span>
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
