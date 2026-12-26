//! Hokusai app: window around the Python core.
//!
//! Die App rechnet nichts selbst. Jede Aktion ist ein `bench`-Befehl (dieselbe CLI, die man auch im
//! Terminal nutzt). Befehle mit `--json` liefern JSON-Zeilen; lange Befehle (Download, Messung)
//! laufen als Hintergrundprozess und melden jede Zeile als Ereignis `bench://line` ans Fenster.

use serde::Serialize;
use serde_json::{json, Value};
use std::collections::HashMap;
use std::io::{BufRead, BufReader};
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::sync::{Arc, Mutex};
use tauri::{AppHandle, Emitter, Manager, State};

#[derive(Default)]
struct Jobs(Arc<Mutex<HashMap<String, Child>>>);

struct Core {
    bench: PathBuf,
    workdir: PathBuf,
}

#[derive(Serialize, Clone)]
struct Line {
    job: String,
    stream: &'static str,
    json: Option<Value>,
    text: String,
}

/// Python-Kern finden: ATELIER_BENCH, dann der mitgelieferte Kern (Installer: Ressource `core/`),
/// dann eine Datei neben der App, dann `bench` im PATH.
fn find_bench(resources: Option<PathBuf>) -> PathBuf {
    if let Ok(p) = std::env::var("ATELIER_BENCH") {
        return PathBuf::from(p);
    }
    // Entwicklung: der Kern aus der .venv des Repos (uv venv && uv pip install -e ".[dev]").
    #[cfg(debug_assertions)]
    {
        let venv = repo_root().join(".venv").join(if cfg!(windows) { "Scripts/bench.exe" } else { "bin/bench" });
        if venv.is_file() {
            return venv;
        }
    }
    let exe = if cfg!(windows) { "bench.exe" } else { "bench" };
    if let Some(res) = resources {
        let cand = res.join("core").join(exe);
        if cand.is_file() {
            return cand;
        }
    }
    if let Ok(me) = std::env::current_exe() {
        if let Some(dir) = me.parent() {
            let cand = dir.join(exe);
            if cand.is_file() {
                return cand;
            }
        }
    }
    PathBuf::from(exe)
}

#[cfg(debug_assertions)]
fn repo_root() -> PathBuf {
    Path::new(env!("CARGO_MANIFEST_DIR")).join("../..").canonicalize().unwrap_or_default()
}

fn command(core: &Core, args: &[String]) -> Command {
    let mut cmd = Command::new(&core.bench);
    cmd.args(args)
        .current_dir(&core.workdir)
        .env("NO_COLOR", "1")
        .env("ATELIER_LANG", "en")
        .env("ATELIER_PROGRESS", "1")
        .env("PYTHONUNBUFFERED", "1")
        .env("PYTHONIOENCODING", "utf-8")
        .env("COLUMNS", "110")
        .stdin(Stdio::null());
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        cmd.creation_flags(0x0800_0000); // CREATE_NO_WINDOW
    }
    cmd
}

/// `Hokusai.AppImage terminal …`: the command `hokusai` from inside the AppImage, without a window.
#[cfg(target_os = "linux")]
fn terminal() -> ! {
    use std::os::unix::process::CommandExt;
    let me = std::env::current_exe().unwrap_or_default();
    let core = me.parent().and_then(Path::parent).unwrap_or(Path::new("/usr")).join("lib/Hokusai Bench/core/bench");
    let mut cmd = Command::new(&core);
    cmd.arg("hokusai").args(std::env::args().skip(2));
    if let Ok(dir) = std::env::var("OWD") {
        cmd.current_dir(dir); // the folder in which the user typed the command
    }
    let e = cmd.exec(); // comes back only when it could not start
    eprintln!("{}: {e}", core.display());
    std::process::exit(1)
}

fn start_error(core: &Core, e: std::io::Error) -> String {
    format!(
        "Could not start the Hokusai core ({}): {}. Set its path with ATELIER_BENCH.",
        core.bench.display(),
        e
    )
}

/// The line that names the error. After a crash PyInstaller adds its own last line, which says nothing.
fn last_error(stderr: &str) -> &str {
    stderr.lines().rev().map(str::trim).find(|l| !l.is_empty() && !l.starts_with("[PYI-")).unwrap_or("no message")
}

/// Kurzer Befehl mit `--json`: wartet auf das Ende und gibt alle JSON-Zeilen zurück.
#[tauri::command]
async fn bench_json(core: State<'_, Core>, args: Vec<String>) -> Result<Vec<Value>, String> {
    let out = command(&core, &args)
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .output()
        .map_err(|e| start_error(&core, e))?;
    let lines: Vec<Value> = String::from_utf8_lossy(&out.stdout)
        .lines()
        .filter_map(|l| serde_json::from_str(l).ok())
        .collect();
    if let Some(err) = lines.iter().find(|v| v["event"] == "error") {
        return Err(err["message"].as_str().unwrap_or("Error").to_string());
    }
    if !out.status.success() {
        let stderr = String::from_utf8_lossy(&out.stderr);
        let code = out.status.code().map_or("a signal".to_string(), |c| format!("code {c}"));
        return Err(format!("The Hokusai core stopped with {code}: {}", last_error(&stderr)));
    }
    Ok(lines)
}

fn pump<R: std::io::Read + Send + 'static>(app: AppHandle, job: String, stream: &'static str, reader: R) {
    std::thread::spawn(move || {
        // Read raw lines and decode lossily: with lines() one invalid UTF-8 byte ended the loop,
        // nobody drained the pipe any more and the core blocked on its next write.
        let mut reader = BufReader::new(reader);
        let mut buf = Vec::new();
        loop {
            buf.clear();
            match reader.read_until(b'\n', &mut buf) {
                Ok(0) | Err(_) => break,
                Ok(_) => {}
            }
            let line = String::from_utf8_lossy(&buf).trim_end_matches(['\r', '\n']).to_string();
            let parsed = serde_json::from_str::<Value>(&line).ok().filter(|v| v.is_object());
            let _ = app.emit("bench://line", Line { job: job.clone(), stream, json: parsed, text: line });
        }
    });
}

/// Langer Befehl im Hintergrund. Jede Ausgabezeile kommt als `bench://line`, das Ende als `bench://exit`.
/// Mit `talk` bleibt stdin offen, `bench_send` schickt dann Zeilen an den Befehl (Euler).
#[tauri::command]
fn bench_start(app: AppHandle, core: State<'_, Core>, jobs: State<'_, Jobs>, job: String, args: Vec<String>, talk: Option<bool>) -> Result<(), String> {
    let mut map = jobs.0.lock().unwrap();
    if map.contains_key(&job) {
        return Err(format!("{job} is already running"));
    }
    let mut child = command(&core, &args)
        .stdin(if talk.unwrap_or(false) { Stdio::piped() } else { Stdio::null() })
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .map_err(|e| start_error(&core, e))?;
    pump(app.clone(), job.clone(), "stdout", child.stdout.take().unwrap());
    pump(app.clone(), job.clone(), "stderr", child.stderr.take().unwrap());
    map.insert(job.clone(), child);
    drop(map);

    let jobs = jobs.0.clone();
    std::thread::spawn(move || loop {
        std::thread::sleep(std::time::Duration::from_millis(300));
        let mut map = jobs.lock().unwrap();
        let Some(child) = map.get_mut(&job) else {
            let _ = app.emit("bench://exit", json!({"job": job, "code": null, "cancelled": true}));
            return;
        };
        if let Ok(Some(status)) = child.try_wait() {
            map.remove(&job);
            let _ = app.emit("bench://exit", json!({"job": job, "code": status.code(), "cancelled": false}));
            return;
        }
    });
    Ok(())
}

/// Eine JSON-Zeile an einen laufenden Befehl schicken, der mit `talk` gestartet wurde.
#[tauri::command]
fn bench_send(jobs: State<'_, Jobs>, job: String, message: Value) -> Result<(), String> {
    use std::io::Write;
    let mut map = jobs.0.lock().unwrap();
    let stdin = map.get_mut(&job).and_then(|c| c.stdin.as_mut()).ok_or_else(|| format!("{job} is not running"))?;
    writeln!(stdin, "{message}").and_then(|_| stdin.flush()).map_err(|e| e.to_string())
}

/// Hintergrund-Befehl beenden. Ein Download lässt seine .part-Datei liegen und setzt später fort.
#[tauri::command]
fn bench_cancel(jobs: State<'_, Jobs>, job: String) -> Result<(), String> {
    if let Some(mut child) = jobs.0.lock().unwrap().remove(&job) {
        // macOS/Linux: ask politely first (SIGTERM), so the core saves its state and stops
        // llama-server. Windows: the core's job object takes llama-server down with it.
        #[cfg(unix)]
        {
            let _ = Command::new("kill").args(["-TERM", &child.id().to_string()]).status();
            for _ in 0..50 {
                if let Ok(Some(_)) = child.try_wait() {
                    return Ok(());
                }
                std::thread::sleep(std::time::Duration::from_millis(100));
            }
        }
        let _ = child.kill();
        let _ = child.wait();
    }
    Ok(())
}

/// Hugging-Face-Token setzen. Der Token geht über stdin an den Kern, nie als Argument
/// (Argumente sind für andere Prozesse sichtbar) und nie ins Log.
#[tauri::command]
async fn set_hf_token(core: State<'_, Core>, token: String) -> Result<Value, String> {
    use std::io::Write;
    let args: Vec<String> = ["models", "--json", "token", "--set"].iter().map(|s| s.to_string()).collect();
    let mut child = command(&core, &args)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::null())
        .spawn()
        .map_err(|e| start_error(&core, e))?;
    child
        .stdin
        .take()
        .unwrap()
        .write_all(format!("{}\n", token.trim()).as_bytes())
        .map_err(|e| e.to_string())?;
    let out = child.wait_with_output().map_err(|e| e.to_string())?;
    let last: Value = String::from_utf8_lossy(&out.stdout)
        .lines()
        .filter_map(|l| serde_json::from_str(l).ok())
        .last()
        .unwrap_or(Value::Null);
    if last["event"] == "error" {
        return Err(last["message"].as_str().unwrap_or("Error").to_string());
    }
    Ok(last)
}

#[derive(Serialize)]
struct Report {
    name: String,
    path: String,
    has_report: bool,
    is_score: bool,
}

/// Läufe im Ergebnisordner, neueste zuerst.
#[tauri::command]
fn list_runs(core: State<'_, Core>) -> Vec<Report> {
    let mut out: Vec<Report> = std::fs::read_dir(core.workdir.join("results"))
        .into_iter()
        .flatten()
        .flatten()
        .filter(|e| e.path().join("runs.jsonl").is_file())
        .map(|e| {
            let report = e.path().join("report.html");
            Report {
                name: e.file_name().to_string_lossy().into_owned(),
                has_report: report.is_file(),
                is_score: e.path().join("score.json").is_file(),
                path: report.to_string_lossy().into_owned(),
            }
        })
        .collect();
    out.sort_by(|a, b| b.name.cmp(&a.name));
    out
}

/// Bericht im Standard-Browser öffnen; nur Dateien im Ergebnisordner.
#[tauri::command]
fn open_report(core: State<'_, Core>, path: String) -> Result<(), String> {
    let p = Path::new(&path).canonicalize().map_err(|e| e.to_string())?;
    let root = core.workdir.join("results").canonicalize().map_err(|e| e.to_string())?;
    if !p.starts_with(&root) || p.extension().and_then(|s| s.to_str()) != Some("html") {
        return Err("Only reports from the results folder".into());
    }
    let opener = if cfg!(target_os = "macos") {
        Command::new("open").arg(&p).spawn()
    } else if cfg!(windows) {
        Command::new("explorer").arg(&p).spawn()
    } else {
        Command::new("xdg-open").arg(&p).spawn()
    };
    opener.map(|_| ()).map_err(|e| e.to_string())
}

/// Live-Staffelei: aktueller Leinwand-Zustand, den der MCP-Server beim Zeichnen schreibt.
/// Den Pfad nennt der Kern (`bench canvas --where`); gelesen wird nur `easel/state.json`.
#[tauri::command]
fn easel_state(path: String) -> Result<Option<Value>, String> {
    let p = Path::new(&path);
    let ok = p.file_name().and_then(|s| s.to_str()) == Some("state.json")
        && p.parent().and_then(|d| d.file_name()).and_then(|s| s.to_str()) == Some("easel");
    if !ok {
        return Err("Only the easel state file".into());
    }
    match std::fs::read_to_string(p) {
        Ok(text) => Ok(serde_json::from_str(&text).ok()),
        Err(_) => Ok(None),
    }
}

#[tauri::command]
fn app_info(core: State<'_, Core>) -> Value {
    json!({"bench": core.bench.display().to_string(), "workdir": core.workdir.display().to_string(),
           "version": env!("CARGO_PKG_VERSION")})
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    #[cfg(target_os = "linux")]
    if std::env::args().nth(1).as_deref() == Some("terminal") {
        terminal();
    }
    tauri::Builder::default()
        .manage(Jobs::default())
        .setup(|app| {
            let workdir = match std::env::var("ATELIER_WORKDIR") {
                Ok(p) => PathBuf::from(p),
                // Entwicklung: Repo-Ordner, damit die Galerie die bisherigen results/ zeigt.
                #[cfg(debug_assertions)]
                Err(_) => repo_root(),
                #[cfg(not(debug_assertions))]
                Err(_) => app.path().app_data_dir()?,
            };
            std::fs::create_dir_all(&workdir)?;
            app.manage(Core { bench: find_bench(app.path().resource_dir().ok()), workdir });
            Ok(())
        })
        .on_window_event(|window, event| {
            if let tauri::WindowEvent::Destroyed = event {
                // Kein Hintergrundprozess überlebt das Fenster (sonst bliebe llama-server geladen).
                let jobs = window.state::<Jobs>();
                for (_, mut child) in jobs.0.lock().unwrap().drain() {
                    let _ = child.kill();
                }
            }
        })
        .invoke_handler(tauri::generate_handler![bench_json, bench_start, bench_send, bench_cancel, set_hf_token, list_runs, open_report, easel_state, app_info])
        .run(tauri::generate_context!())
        .expect("Hokusai could not start");
}

#[cfg(test)]
mod tests {
    use super::last_error;

    #[test]
    fn error_line_of_a_crash() {
        let crash = "Traceback (most recent call last):\n  File \"entry.py\", line 60\nPermissionError: [Errno 13] Permission denied\n[PYI-66:ERROR] Failed to execute script 'entry' due to unhandled exception!\n";
        assert_eq!(last_error(crash), "PermissionError: [Errno 13] Permission denied");
        assert_eq!(last_error("\n"), "no message");
    }
}
