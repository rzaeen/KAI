# KAI Distribution & Update Notes (Linux/macOS + Signing)

هذه ملاحظات وملفات بناء فقط؛ لم تُبنَ حزم فعلية هنا لعدم توفر أدوات Tauri/Rust وأدوات التغليف في بيئة التطوير الحالية. لا تُعدّل `apps/desktop` من هذا المستند.

## Tauri build (Linux/macOS)
- المتطلبات: Node.js 20+، Rust stable + cargo، Tauri CLI (`cargo install tauri-cli --version "^2"` أو `npx @tauri-apps/cli`)، ومكتبات النظام: `libwebkit2gtk-4.1-dev build-essential curl wget file libxdo-dev libssl-dev libayatana-appindicator3-dev librsvg2-dev` على Debian/Ubuntu، وXcode Command Line Tools على macOS.
- أوامر مرجعية (من جذر المستودع):
  - `./scripts/desktop-build-linux-macos.sh linux` → يبني حزمة Tauri Linux (`apps/desktop/src-tauri`) إن وُجدت الأدوات.
  - `./scripts/desktop-build-linux-macos.sh macos` → يبني `.app`/`.dmg` على macOS.
- سكربت CI جاهز في `.github/workflows/desktop-linux-macos.yml` (matrix: ubuntu-22.04, macos-14). يفشل بوضوح إن كانت أدوات البناء غير مثبتة؛ لا يرفع أي إصدار.
- إعدادات التوقيع (تُمرّر كأسرار CI فقط، لا تُحفظ في المستودع):
  - macOS: `APPLE_CERTIFICATE`, `APPLE_CERTIFICATE_PASSWORD`, `APPLE_SIGNING_IDENTITY`, `APPLE_ID`, `APPLE_PASSWORD`, `APPLE_TEAM_ID`، ثم `codesign` + `notarytool` (Tauri يُدير ذلك عبر `bundle.macOS.signingIdentity`).
  - Windows (للتوزيع لاحقاً): شهادة Authenticode (`signtool` / شهادة EV) و`WINDOWS_CERTIFICATE`/`WINDOWS_CERTIFICATE_PASSWORD` في CI؛ التوقيع يتطلب شهادة مدفوعة وحساباً خارجياً.
  - Linux: لا توقيع مركزي؛ يُنصح بنشر `SHA256SUMS` وتوقيع GPG اختياري بمفتاح المشرفين.
- **حدود صريحة**: لا يمكن إنتاج حزم موقعة أو نشر متاجر iOS/Android هنا: يتطلب ذلك حسابات Apple/Google ومفاتيح توقيع وشهادات وأجهزة بناء خارجية. لا يُدّعى إنجازها في الكود.

## Update / distribution
- `kai update --check [--json]`: فحص GitHub releases فقط دون كتابة.
- `kai update --install --yes [--json]`: يختار asset المتوافق مع المنصة (`*.zip` / `*.tar.gz`)، يتحقق من checksum إن وُجد (`checksums.txt`/`SHA256SUMS`/`<asset>.sha256` أو `KAI_UPDATE_ASSET_URL`)، يستخرج بأمان إلى `<data_dir>/updates/<version>` ويكتب `updates/current.json`. لا ينفّذ أي كود من الحزمة ولا يستبدل التثبيت الجاري؛ التبديل الفعلي للملفات التنفيذية يحتاج خطوة تثبيت خارجية بعد إغلاق KAI.
- عند عدم توفر release asset متوافق أو فشل checksum يُلغى التثبيت دون تعديل التثبيت الحالي.
