from __future__ import annotations

import html
import json
from pathlib import Path
from typing import Any


def write_html(payload: dict[str, Any], path: Path, top: int = 100, theme: str = "light") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    disk = payload.get("disk", {})
    chrome = payload.get("chrome", {})
    edge = payload.get("edge", {})
    alerts = payload.get("alerts", [])
    errors = payload.get("errors", [])
    artifacts = payload.get("artifacts", {})
    total_bytes = sum(root.get("bytes_total", 0) for root in disk.get("roots", []))
    total_files = sum(root.get("files_count", 0) for root in disk.get("roots", []))
    large_files = [item for root in disk.get("roots", []) for item in root.get("large_files", [])]
    small_folders = [item for root in disk.get("roots", []) for item in root.get("small_file_folders", [])]
    origins = [item for report in chrome.get("quota_reports", []) for item in report.get("origins", [])]
    data_json = json.dumps(payload, ensure_ascii=False).replace("</", "<\\/")
    theme = theme if theme in {"light", "dark"} else "light"
    html_text = f"""<!doctype html>
<html lang="pt-BR"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Disk &amp; Chrome Monitor</title><style>{_css(theme)}</style></head><body data-theme="{theme}">
<aside><h1>Disk &amp; Chrome<br>Monitor</h1><nav>
<a href="#overview">Visão geral</a><a href="#disk">Disco</a><a href="#chrome">Chrome</a><a href="#edge">Edge</a><a href="#history">Histórico</a><a href="#errors">Erros</a><a href="#about">Sobre</a>
</nav></aside><main><header><p class="eyebrow">AUDITORIA LOCAL · SOMENTE LEITURA</p><h2>Resumo da execução</h2><p>{_e(payload.get('execution', {}).get('started_at', ''))} · status <strong>{_e(payload.get('execution', {}).get('status', ''))}</strong></p><label class="search">Buscar nas tabelas <input id="table-search" type="search" placeholder="nome, caminho, origem..." aria-label="Buscar nas tabelas"></label></header>
<section id="overview"><div class="cards">{_card('Espaço monitorado', _bytes(total_bytes))}{_card('Arquivos analisados', str(total_files))}{_card('Arquivos grandes', str(len(large_files)))}{_card('Perfis Chrome', str(len(chrome.get('profiles', []))))}{_card('Perfis Edge', str(len(edge.get('profiles', []))))}{_card('Origens quota', str(len(origins)))}{_card('Alertas', str(len(alerts)))}</div>
<div class="panel"><h3>Alertas prioritários</h3>{_alerts(alerts)}</div></section>
<section id="disk"><h2>Monitoramento do disco</h2><div class="panel"><h3>Raízes e volumes</h3>{_roots(disk.get('roots', []))}</div><div class="panel"><h3>Arquivos grandes <small>{len(large_files)} encontrados</small></h3>{_large_files(_limit(large_files, top))}</div><div class="panel"><h3>Pastas com muitos arquivos pequenos</h3>{_small_folders(_limit(small_folders, top))}</div></section>
<section id="chrome"><h2>Monitoramento do Chrome</h2><div class="panel"><h3>Perfis</h3>{_profiles(chrome.get('profiles', []))}</div><div class="panel"><h3>Armazenamento por origem <small>{len(origins)} registros</small></h3>{_origins(_limit(origins, top))}</div></section>
<section id="edge"><h2>Monitoramento do Edge</h2><div class="panel"><h3>Perfis e cache</h3>{_profiles(edge.get('profiles', []))}</div></section>
<section id="history"><h2>Histórico</h2><div class="panel">{_history(payload.get('comparison', {}), payload.get('history', []))}</div></section>
<section id="errors"><h2>Erros e itens ignorados</h2><div class="panel">{_errors(errors)}</div></section>
<section id="about"><h2>Sobre esta execução</h2><div class="panel"><dl><dt>Run ID</dt><dd>{_e(payload.get('execution', {}).get('run_id', ''))}</dd><dt>Duração</dt><dd>{_e(str(payload.get('execution', {}).get('duration_ms', '')))} ms</dd><dt>Artefatos</dt><dd>{_links(artifacts)}</dd></dl></div></section>
</main><script type="application/json" id="monitor-data">{data_json}</script><script>{_js()}</script></body></html>"""
    path.write_text(html_text, encoding="utf-8")


def _e(value: Any) -> str:
    return html.escape(str(value), quote=True)


def _limit(items: list[Any], top: int) -> list[Any]:
    return items if top == 0 else items[:top]


def _card(title: str, value: str) -> str:
    return f'<article class="card"><span>{_e(title)}</span><strong>{_e(value)}</strong></article>'


def _bytes(value: int) -> str:
    units = ["B", "KiB", "MiB", "GiB", "TiB"]
    number = float(value)
    unit = units[0]
    for unit in units:
        if number < 1024 or unit == units[-1]:
            break
        number /= 1024
    return f"{number:.2f} {unit}"


def _table(headers: list[str], rows: list[list[Any]]) -> str:
    head = "".join(f"<th>{_e(item)}</th>" for item in headers)
    body = "".join("<tr>" + "".join(f"<td>{_e(item)}</td>" for item in row) + "</tr>" for row in rows)
    return f'<div class="table-wrap"><table><thead><tr>{head}</tr></thead><tbody>{body or "<tr><td colspan=" + str(len(headers)) + ">Nenhum registro.</td></tr>"}</tbody></table></div>'


def _roots(roots: list[dict[str, Any]]) -> str:
    rows = []
    for root in roots:
        volume = root.get("volume") or {}
        rows.append([root.get("root_path", ""), _bytes(root.get("bytes_total", 0)), root.get("files_count", 0), f"{volume.get('free_percent', '—')}% livre", root.get("root_kind", "")])
    return _table(["Raiz", "Tamanho", "Arquivos", "Volume", "Tipo"], rows)


def _large_files(files: list[dict[str, Any]]) -> str:
    return _table(["Nome", "Tamanho", "Pasta", "Caminho"], [[item.get("name", ""), _bytes(item.get("size_bytes", 0)), item.get("parent", ""), item.get("path", "")] for item in files])


def _small_folders(folders: list[dict[str, Any]]) -> str:
    return _table(["Pasta", "Arquivos pequenos", "Espaço", "Diretos"], [[item.get("path", ""), item.get("small_file_count", 0), _bytes(item.get("small_bytes", 0)), item.get("direct_small_file_count", 0)] for item in folders])


def _profiles(profiles: list[dict[str, Any]]) -> str:
    return _table(["Perfil", "Tamanho", "Arquivos", "Diretórios", "Principais diretórios"], [[profile.get("name", ""), _bytes(profile.get("bytes_total", 0)), profile.get("files_count", 0), profile.get("directories_count", 0), ", ".join(item.get("relative_path", "") for item in profile.get("directories", [])[:4])] for profile in profiles])


def _origins(origins: list[dict[str, Any]]) -> str:
    return _table(["Origem", "Uso", "Último acesso", "Tipo", "Relatório"], [[item.get("origin", ""), _bytes(item.get("usage_bytes", 0)) if item.get("usage_bytes") is not None else "ausente", item.get("last_accessed_unix") or "ausente", item.get("storage_type") or "ausente", item.get("source_report", "")] for item in origins])


def _alerts(alerts: list[dict[str, Any]]) -> str:
    levels = sorted({str(item.get("level", "")) for item in alerts if item.get("level")})
    rules = sorted({str(item.get("rule", "")) for item in alerts if item.get("rule")})
    level_options = '<option value="">Todos os níveis</option>' + "".join(
        f'<option value="{_e(value)}">{_e(value)}</option>' for value in levels
    )
    rule_options = '<option value="">Todas as regras</option>' + "".join(
        f'<option value="{_e(value)}">{_e(value)}</option>' for value in rules
    )
    rows = "".join(
        f'<tr data-alert-level="{_e(item.get("level", ""))}" data-alert-rule="{_e(item.get("rule", ""))}">'
        f'<td>{_e(item.get("level", ""))}</td><td>{_e(item.get("rule", ""))}</td>'
        f'<td>{_e(item.get("subject", ""))}</td><td>{_e(item.get("message", ""))}</td></tr>'
        for item in alerts
    )
    empty = '<tr><td colspan="4">Nenhum registro.</td></tr>'
    return (
        '<div class="alert-filters">'
        '<label>Nível <select id="alert-level-filter">' + level_options + '</select></label>'
        '<label>Regra <select id="alert-rule-filter">' + rule_options + '</select></label>'
        '</div>'
        '<div class="table-wrap"><table id="alerts-table"><thead><tr>'
        '<th>Nível</th><th>Regra</th><th>Assunto</th><th>Mensagem</th>'
        f'</tr></thead><tbody>{rows or empty}</tbody></table></div>'
    )


def _errors(errors: list[dict[str, Any]]) -> str:
    return _table(["Componente", "Operação", "Tipo", "Caminho", "Mensagem"], [[item.get("component", ""), item.get("operation", ""), item.get("kind", ""), item.get("path", ""), item.get("message", "")] for item in errors])


def _history(comparison: dict[str, Any], history: list[dict[str, Any]]) -> str:
    if not comparison.get("available"):
        return '<p class="empty">Ainda não há uma execução anterior comparável.</p>'
    rows = [[item.get("path", ""), _bytes(item.get("before_bytes") or 0), _bytes(item.get("after_bytes", 0)), _bytes(item.get("delta_bytes") or 0)] for item in comparison.get("roots", [])]
    return "<h3>Variação por raiz</h3>" + _table(["Raiz", "Anterior", "Atual", "Variação"], rows) + f'<p class="muted">{len(history)} execuções recentes registradas.</p>'


def _links(artifacts: dict[str, str]) -> str:
    return " · ".join(f'<a href="{_e(value)}">{_e(key)}</a>' for key, value in artifacts.items()) or "nenhum"


def _css(theme: str = "light") -> str:
    dark = "" if theme == "light" else "body[data-theme=dark]{background:#0f1720;color:#e7eef4}body[data-theme=dark] .card,body[data-theme=dark] .panel{background:#17232e;border-color:#304351;box-shadow:0 5px 20px #0005}body[data-theme=dark] th{background:#20313e;color:#b9c7d3}body[data-theme=dark] td{border-color:#304351}body[data-theme=dark] .search{color:#b9c7d3}body[data-theme=dark] .search input{background:#101820;color:#e7eef4;border-color:#496171}body[data-theme=dark] .empty{background:#20313e;color:#b9c7d3}"
    return """*{box-sizing:border-box}body{margin:0;background:#f4f6f8;color:#17202a;font:14px system-ui,-apple-system,Segoe UI,sans-serif;display:flex}aside{position:sticky;top:0;height:100vh;width:240px;background:#101820;color:#eaf2f8;padding:28px 20px}aside h1{font-size:19px;line-height:1.25;margin:0 0 36px}nav{display:grid;gap:8px}nav a{color:#b9c7d3;text-decoration:none;padding:9px;border-radius:8px}nav a:hover,nav a:focus{background:#263746;color:#fff;outline:2px solid #6bd5ff}main{max-width:1400px;width:100%;padding:40px clamp(20px,5vw,64px)}header{margin-bottom:28px}.eyebrow{color:#287d9b;font-size:11px;font-weight:700;letter-spacing:.12em}.search{display:flex;align-items:center;gap:10px;margin-top:18px;color:#52636e;font-size:12px}.search input{max-width:420px;flex:1;padding:10px 12px;border:1px solid #cbd7de;border-radius:8px;font:inherit}.search input:focus{outline:2px solid #6bd5ff}.alert-filters{display:flex;flex-wrap:wrap;gap:10px;margin:0 0 16px}.alert-filters label{display:grid;gap:5px;color:#52636e;font-size:12px}.alert-filters select{min-width:180px;padding:8px;border:1px solid #cbd7de;border-radius:8px;background:#fff;font:inherit}h2{font-size:30px;margin:4px 0 8px}h3{font-size:18px;margin:0 0 16px}section{scroll-margin-top:24px;margin:36px 0}.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:12px;margin-bottom:18px}.card,.panel{background:#fff;border:1px solid #dce4ea;border-radius:14px;box-shadow:0 5px 20px #17202a0b}.card{padding:18px;display:grid;gap:10px}.card span,small,.muted{color:#687783;font-size:12px}.card strong{font-size:22px}.panel{padding:20px;margin:14px 0;overflow:hidden}.table-wrap{overflow:auto}table{border-collapse:collapse;width:100%;min-width:620px}th,td{text-align:left;padding:11px 10px;border-bottom:1px solid #e8edf0;vertical-align:top}th{font-size:11px;text-transform:uppercase;letter-spacing:.06em;color:#60717c;background:#f8fafb}td{max-width:420px;overflow-wrap:anywhere}.empty{padding:18px;background:#f8fafb;color:#687783;border-radius:8px}dl{display:grid;grid-template-columns:180px 1fr;gap:10px}dt{font-weight:700;color:#52636e}dd{margin:0;overflow-wrap:anywhere}a{color:#176b8a}@media(max-width:760px){body{display:block}aside{position:static;width:auto;height:auto}nav{display:flex;flex-wrap:wrap}main{padding:24px 14px}h2{font-size:25px}dl{grid-template-columns:1fr}}""" + dark


def _js() -> str:
    return """document.querySelectorAll('table').forEach(function(table){table.setAttribute('role','table')});const search=document.getElementById('table-search');search.addEventListener('input',function(){const term=search.value.toLocaleLowerCase();document.querySelectorAll('tbody tr').forEach(function(row){row.hidden=term&&!row.textContent.toLocaleLowerCase().includes(term)})});const level=document.getElementById('alert-level-filter');const rule=document.getElementById('alert-rule-filter');function filterAlerts(){const selectedLevel=level.value;const selectedRule=rule.value;document.querySelectorAll('#alerts-table tbody tr').forEach(function(row){row.hidden=(selectedLevel&&row.dataset.alertLevel!==selectedLevel)||(selectedRule&&row.dataset.alertRule!==selectedRule)})}if(level&&rule){level.addEventListener('change',filterAlerts);rule.addEventListener('change',filterAlerts)}"""
