/// KAI Desktop: a thin Tauri shell around the KAI web interface.
/// The KAI engine (FastAPI gateway) is started separately with `kai serve`.
#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    tauri::Builder::default()
        .run(tauri::generate_context!())
        .expect("error while running KAI desktop");
}
