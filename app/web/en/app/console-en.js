/* console-en.js — English UI layer for the Sanitized Data workbench (/en/app).
 *
 * app.js is the production engine and is NOT modified here. This file is a
 * UI-only translation layer: it watches the DOM (MutationObserver) and
 * translates interface copy that app.js generates at runtime.
 *
 * It never translates document content, file names, entity values or user
 * data: those nodes are excluded below, and only whole-string UI matches (an
 * exact dictionary hit or a fully anchored pattern) are rewritten.
 */
(function () {
  'use strict';

  /* ─────────────── UI copy: exact whole-string matches ─────────────── */
  const D = {
    // ── shell / topbar / footer ──
    '数据隐站': 'Sanitized Data',
    '本机': 'Local',
    '投放': 'Drop', '识别': 'Detect', '对照': 'Compare', '交付': 'Deliver',
    '回件': 'Restore', '授权': 'Licence', '专注': 'Focus',
    '回到首页': 'Back to home', '当前文件': 'Current file',
    '站点导航': 'Site navigation', '流程与工具': 'Workflow and tools', '流程': 'Workflow',
    '专注模式（Ctrl+Shift+\\）': 'Focus mode (Ctrl+Shift+\\)',
    '专注模式': 'Focus mode', '退出专注模式': 'Exit focus mode',
    '检查更新': 'Check updates', '发现新版本': 'New version available',
    '授权状态': 'Licence status',
    '正在确认本机状态…': 'Checking local status…',
    '本机处理': 'On-device', '不联网': 'No network',
    '本机处理 · 不联网': 'On-device · No network',
    '本机处理 · 未确认断网': 'On-device · network not confirmed off',
    '本机服务未连接': 'Local service not connected',
    '本机处理 · 不联网 · 不留存 · 不上传': 'On-device · No network · Not retained · Never uploaded',
    '数据隐站 · 本机服务': 'Sanitized Data · Local service',
    '本机处理，文件不出这台机器。': 'On-device. The file does not leave this machine.',

    // ── licence chip / editions ──
    '测试版 · 全功能': 'Trial · all features',
    '未授权 · 可开始 3 天试用': 'No licence · 3-day trial available',
    '试用已结束 · 需购买': 'Trial ended · purchase required',
    '已授权': 'Licensed', '已过期': 'Expired', '未授权': 'Unlicensed',
    '个人版': 'Personal', '专业版': 'Professional', '企业版': 'Enterprise', '旗舰版': 'Flagship',
    '永久': 'perpetual',

    // ── drop screen: app.js injected settings ──
    '证件脱敏（身份证）': 'ID redaction (ID card)', '证件脱敏': 'ID redaction',
    '关键字段（默认）': 'Key fields (default)', '关键字段': 'Key fields', '整卡涂黑': 'Whole card',
    '遮头像/姓名/身份证号/住址 + 反面签发机关/有效期': 'photo / name / ID number / address + issuing authority / validity',
    '整卡覆盖（公开 / 不确定场景推荐）': 'full-card cover (recommended for public or uncertain cases)',
    '关键字段（遮头像/姓名/身份证号/住址 + 反面签发机关/有效期）': 'Key fields (photo / name / ID number / address + issuing authority / validity)',
    '整卡涂黑（整卡覆盖（公开 / 不确定场景推荐））': 'Whole card (full cover, recommended for public or uncertain cases)',
    '关键字段：遮头像/姓名/身份证号/住址 + 反面签发机关/有效期': 'Key fields: photo / name / ID number / address + issuing authority / validity',
    '整卡涂黑：整卡覆盖（公开 / 不确定场景推荐）': 'Whole card: full-card cover (recommended for public or uncertain cases)',
    '关键字段：遮头像 / 姓名 / 身份证号 / 住址 + 反面签发机关 / 有效期；整卡：整卡覆盖（公开 / 不确定场景推荐）': 'Key fields: photo / name / ID number / address + issuing authority / validity. Whole card: full cover (recommended for public or uncertain cases)',
    '证件脱敏档位': 'ID redaction mode',
    '当前任务使用的档位；改动选择只影响下一次投放': 'Mode for the current job; changes apply to the next drop',
    '本次任务：开': 'This job: on', '本次任务：关': 'This job: off',
    '精确时间模糊化（默认关）': 'Exact-time blur (off by default)',
    '精确时间模糊化': 'Exact-time blur', '时间模糊': 'Time blur',
    '仅影响精确时刻（如 14:32:05）；日期/业务时间是否保留由后端按策略。': 'Only exact times (e.g. 14:32:05) are changed; dates and business times follow the backend policy.',
    '改动开关只影响下一次投放': 'Changes apply to the next drop',
    '开（仅精确时刻）': 'on (exact time only)',
    '关（默认，保留原始时刻）': 'off (default, original time kept)',
    '开': 'on', '关': 'off',

    // ── safety banners (app.js injected) ──
    '启用严格模式（整卡+全部涂黑）': 'Enable strict mode (whole card + black out everything)',
    '本次不启用': 'Not now', '已启用': 'Enabled',
    '本次会话先收起这条提示（不会启用严格模式）': 'Hide this note for this session (strict mode will not be enabled)',
    '已启用未成年人严格模式（整卡 + 全部涂黑）。': 'Minor strict mode is on (whole card + black out everything).',
    '检测到未满14周岁信息，建议启用未成年人严格模式。': 'Data of a child under 14 was detected. Minor strict mode is recommended.',
    '整图涂黑': 'Black out page',

    // ── console: strictness / counts / panes ──
    '宽松': 'Loose', '标准': 'Standard', '最严': 'Strict',
    '严格度': 'Strictness', '宽松 / 标准 / 最严': 'Loose / Standard / Strict',
    '共': 'found', '已处理': 'done', '待确认': 'to review',
    '原件': 'ORIGINAL', '可外发版': 'RELEASABLE', '可外发': 'RELEASABLE',
    '换名': 'Rename', '涂黑': 'Black bar',
    '换名版': 'Rename copy', '涂黑版': 'Black-bar copy',
    '可还原': 'Reversible', '不可还原': 'Irreversible',
    '按住黑条可透视': 'Hold a bar to peek',
    '按住黑条 300 毫秒可透视原值 · 松手复原': 'Hold a bar for 300 ms to peek · release to restore',
    '照片/扫描件：自动识别不到的内容，用「整图涂黑」一次盖掉 · 按住黑条 300 毫秒可透视': 'Photo / scan: content detection missed can be covered once with “Black out page” · hold a bar for 300 ms to peek',
    '隐去清单': 'Findings', '悬停条目可点「不脱敏」': 'Hover an item to keep it unredacted',
    '全部接受': 'Accept all', '逐条确认': 'Review each',
    '框选补漏': 'Box a miss', '交 付': 'Export',
    '先不导出': 'Not now', '只在本机显示': 'On-device only',
    '成品形态': 'Output mode', '换一个文件': 'Choose another file',
    '非画面数据': 'Metadata-only', '撤销': 'Undo', '不脱敏': 'Keep',
    '其他敏感': 'Other sensitive',
    '这一份文件没有需要隐去的内容。': 'Nothing in this file needs to be hidden.',
    '点一下确认这一处': 'Click to confirm this item',
    '点一下定位': 'Click to locate',
    '非画面敏感数据：导出时随元数据自动剥离，不影响画面': 'Metadata-only sensitive data: stripped with the metadata on export; the page image is unaffected',
    '撤销这一处，不再涂黑': 'Undo this mark; it will not be blacked out',
    '取消这一处脱敏；高敏感个人信息会二次确认': 'Keep this item visible; highly sensitive data asks for a second confirmation',
    '取消这一处脱敏，原文会保留，可撤销': 'Keep this item visible; the original text stays and can be undone',
    '点一下确认 · 右侧可取消脱敏': 'Click to confirm · use the right side to keep it',
    '点一下定位 · 手动添加，可撤销': 'Click to locate · added manually, can be undone',
    '点一下定位 · 右侧可不脱敏': 'Click to locate · keep it on the right',

    // ── preview pane labels (document content itself is never touched) ──
    '敏感内容': 'Sensitive content',
    '原件页面': 'Original page', '可外发版页面': 'Releasable page',
    '按住 300 毫秒可透视原值': 'Hold for 300 ms to peek at the original',
    '已涂黑 · 与下载成品同一套矩形': 'Blacked out · same rectangles as the downloaded copy',
    '双击不脱敏': 'double-click to keep',
    '隐站 · 输入副本': 'SANITIZED DATA · INPUT COPY',
    '隐站 · 输出副本': 'SANITIZED DATA · OUTPUT COPY',
    '内部': 'INTERNAL',
    '已 隐 去 · 可 外 发': 'REDACTED · RELEASABLE',
    '已 隐 去': 'REDACTED',
    '［图片内容］': '[Image content]',
    '这一块是什么？': 'What is this region?',
    '这段文字是什么？': 'What is this text?',

    // ── whole-page blackout (app.js injected) ──
    '⊘ 整图涂黑': '⊘ Black out page',
    '整图脱敏': 'Whole-page redaction',
    '把当前页整页涂黑：照片、场景图里自动识别不到的隐私内容，用这一招一次性盖掉': 'Black out the whole current page: one move covers private content that detection missed in photos and scene images',
    '整图涂黑：把当前页整页涂黑，导出后不可还原': 'Black out page: black out the whole current page; it cannot be undone after export',
    '整图涂黑不可用：当前格式不是图片、扫描件或 PDF': 'Black out page unavailable: this format is not an image, a scan or a PDF',
    '整页涂黑只对图片、扫描件、PDF 有效：当前是文字排版格式（如 DOCX/XLSX），请用「框选补漏」标出要隐去的文字': 'Whole-page blacking works only for images, scans and PDFs. This is a text-layout format (e.g. DOCX/XLSX); use “Box a miss” to mark the text instead',
    '确认涂黑整页': 'Black out the page',
    '已取消，这一页没有被改动。': 'Cancelled. This page was not changed.',
    '整页已加入涂黑，可在右侧清单撤销': 'The page was added to the blackout; undo it in the list on the right',
    '这一页没能整页涂黑，请再试一次。': 'This page could not be blacked out. Try again.',
    '这个文件是文字排版格式，整图涂黑用不上；请用「框选补漏」标出要隐去的文字。': 'This is a text-layout file, so whole-image blacking does not apply. Use “Box a miss” to mark the text to hide.',
    '这个文件是文字排版格式，整页涂黑用不上；请用「框选补漏」标出要隐去的文字。': 'This is a text-layout file, so whole-page blacking does not apply. Use “Box a miss” to mark the text to hide.',

    // ── scan stages / lines ──
    '排队中': 'Queued',
    '正在接收文件…': 'Receiving file…', '文件已收下': 'File received',
    '正在解封文件': 'Unpacking file', '正在辨认扫描件': 'Reading scan',
    '正在逐页识别': 'Detecting pages', '正在换名与涂黑': 'Renaming and blacking out',
    '正在出口自检': 'Re-checking output', '正在装订成品': 'Assembling output',
    '识别完成': 'Detection complete', '等你确认': 'Waiting for review',
    '出了点问题': 'Something went wrong', '正在处理…': 'Processing…',
    '正在建立本机任务…': 'Creating local job…', '清点完成': 'Counting finished',
    '正在修复检测任务…': 'Restoring detection job…',
    '正在恢复检测任务…': 'Restoring detection job…',
    '正在读取文件…': 'Reading file…', '正在读取文件': 'Reading file',
    '正在比对敏感信息…': 'Comparing sensitive data…', '正在停止…': 'Stopping…',
    '正在准备这一页…': 'Preparing this page…',
    '正在装订对照台…': 'Preparing the compare view…',
    '这一页没能准备好。': 'This page could not be prepared.',
    '这一页还没准备好。': 'This page is not ready yet.',
    '已取消': 'Cancelled',
    '本机没有收下这个文件，请再拖一次。': 'The local service did not accept this file. Drop it again.',
    '本机没有给出任务编号，请重新投一次。': 'The local service returned no job id. Drop the file again.',
    '这份文件没能处理，原件没有被改动。': 'This file could not be processed; the original was not changed.',

    // ── toasts / actions generated by app.js ──
    '好': 'OK',
    '取消': 'Cancel', '关闭': 'Close', '完成': 'Done', '重试': 'Retry',
    '返回': 'Back', '上一步': 'Back', '下一步': 'Next',
    '保留': 'Keep', '删除': 'Delete',
    '已全部接受': 'All accepted',
    '已切换为「换名」形态。AI 读到的是假名字，映射表留在本机。': 'Switched to Rename. The AI sees placeholder names; the mapping key stays on this device.',
    '未能全部接受，请再试一次。': 'Could not accept all. Try again.',
    '已启用未成年人严格模式：整卡与全部内容都会涂黑。': 'Minor strict mode is on: the whole card and all content will be blacked out.',
    '已交付 · 换名版生成好了，可以喂给 AI。': 'Delivered · the rename copy is ready for AI.',
    '已交付 · 涂黑版生成好了，可以发出去了。': 'Delivered · the black-bar copy is ready to send.',
    '更新会关闭并重启程序，本机文件不受影响。': 'The update closes and restarts the app. Local files are not affected.',
    '请下载对应安装包手动安装，本机文件不受影响。': 'Download the matching installer and install it manually. Local files are not affected.',
    '重新处理需要重新投放一次文件。': 'Re-processing needs the file dropped again.',
    '没有需要确认的，全部都已经处理好了。': 'Nothing needs review; everything is already handled.',
    '这一处不在预览里，可能已经处理掉了。': 'This item is not in the preview; it may already be handled.',
    '在左边原件上选中要隐去的文字（拖选文字，不要拖框）。按 Esc 退出。': 'Select the text to hide in the original on the left (drag over text, not a box). Press Esc to exit.',
    '在左边原件上拖一个框，标出遗漏的地方。按 Esc 退出。': 'Drag a box on the original on the left to mark what was missed. Press Esc to exit.',
    '请选中要隐去的文字（拖选文字，不要拖框），再选择类型。': 'Select the text to hide (drag over text, not a box), then choose a type.',
    '没有读到选中文字，请重新拖选文字后再选择类型。': 'No selected text was read. Select the text again, then choose a type.',
    '这一块没能读出来，换个位置再拖一次。': 'That region could not be read. Drag again in another spot.',
    '这一处没能补上，请再试一次。': 'This item could not be added. Try again.',
    '已停下。正在识别的那一页会中断，本机不会留下这个文件。': 'Stopped. The page being detected is interrupted and this file is not kept on the device.',
    '这个检测任务已失效，请重新投放文件。': 'This detection job has expired. Drop the file again.',
    '对照台没能准备好，请重新投放文件。': 'The compare view could not be prepared. Drop the file again.',
    '这一页没能准备好，翻到别页再回来试试。': 'This page could not be prepared. Try another page and come back.',
    '没能刷新当前状态，请再试一次。': 'Could not refresh the current state. Try again.',
    '这一处没能确认，请再试一次。': 'This item could not be confirmed. Try again.',
    '这一处没能取消脱敏，请再试一次。': 'This item could not be kept visible. Try again.',
    '恢复失败，请再试一次。': 'Restore failed. Try again.',
    '仍不脱敏': 'Keep visible', '仍要导出': 'Export anyway',
    '已取消导出，原件没有被改动。': 'Export cancelled; the original was not changed.',
    '这份文件里有未脱敏的内嵌图片，当前版本不会自动处理它们。仍要导出吗？': 'This file contains embedded images that are not redacted. This version does not process them automatically. Export anyway?',
    '本机没有接受「仍要导出」的确认，请重启隐站后再试。': 'The local service did not accept “Export anyway”. Restart Sanitized Data and try again.',
    '已取消，这一处仍保持脱敏。': 'Cancelled; this item stays redacted.',
    '正在生成…': 'Generating…',
    '再点一次，确认导出 →': 'Click again to confirm the export →',
    '没能启用严格模式，请再试一次。': 'Could not enable strict mode. Try again.',
    '没有启用严格模式，请再试一次。': 'Strict mode was not enabled. Try again.',
    '没有收到文件，再拖一次试试。': 'No file was received. Drop it again.',
    '这个文件太大了，先换个小一点的。': 'This file is too large. Try a smaller one.',
    '这份文件没能打开，可能是格式不太标准，换一份试试？': 'This file could not be opened; the format may be non-standard. Try another copy?',
    '成品没能生成，原件没有被改动，稍后再试一次。': 'The output could not be created; the original was not changed. Try again later.',
    '出口自检没通过，成品已经销毁，原件没有被改动。': 'The output self-check failed; the output was destroyed and the original was not changed.',
    '这个任务已经不在本机了，请重新投放文件。': 'This job is no longer on this machine. Drop the file again.',
    '这件事本机还没准备好，请重新试一次。': 'This is not ready on this machine yet. Try again.',
    '这一步没走通，请重新试一次。': 'That step failed. Try again.',
    '本机回了看不懂的内容，请重新试一次。': 'The local service returned an unreadable response. Try again.',
    '本机正在忙，等这一份处理完再试。': 'The local service is busy. Wait for this file to finish.',
    '这项操作被拦下了，原件没有被改动。': 'That action was blocked; the original was not changed.',
    '本版本不提供免费使用，请先开始 3 天试用或购买个人版。': 'This edition has no free tier. Start the 3-day trial or buy a personal licence.',
    '本版本不提供免费使用；请先在授权页开始 3 天全功能试用，或购买个人版授权。': 'This edition has no free tier. Start the 3-day full trial on the licence page or buy a personal licence.',
    '该行业规则包需要个人版及以上；请切换通用规则，或升级后使用。': 'This industry rule pack needs a personal licence or above. Switch to general rules or upgrade.',
    '当前任务还没处理完，请等它完成后再建下一个。': 'The current job is not finished. Wait before starting another.',
    '软件组件可能损坏，请使用官方安装包重新安装': 'A component may be damaged. Reinstall from the official installer.',
    '连不上本机的隐站服务，请确认它还在运行。': 'Cannot reach the local Sanitized Data service. Check that it is still running.',
    '本机处理时出了点问题，原件没有被改动。': 'Something went wrong locally; the original was not changed.',
    '处理时出了点问题，原件没有被改动。': 'Something went wrong during processing; the original was not changed.',
    '升级后可以继续处理这份文件。': 'Upgrade to keep processing this file.',

    // ── licence dialog ──
    '需要授权': 'Licence required',
    '需要开始试用或购买': 'Start the trial or buy a licence',
    '这个规则包需要升级': 'This rule pack needs an upgrade',
    '先等当前任务完成': 'Wait for the current job to finish',
    '软件组件可能损坏': 'A component may be damaged',
    '继续使用，需要升级': 'Upgrade required to continue',
    '升级 / 查看价格': 'Upgrade / Pricing',
    '开始试用 / 导入授权': 'Start trial / Import licence',
    '知道了': 'Got it',

    // ── update dialog ──
    '准备下载…': 'Preparing download…', '下载中…': 'Downloading…',
    '安装并重启': 'Install and restart',
    '正在安装，程序即将重启…': 'Installing; the app will restart…',
    '正在重启…': 'Restarting…',
    '立即更新': 'Update now', '稍后': 'Later',
    '下载安装包': 'Download installer', '下载 DMG 安装包': 'Download DMG installer',
    '请下载安装包手动安装。': 'Download the installer and install it manually.',
    '读取更新状态失败，请稍后重试。': 'Could not read the update status. Try again later.',
    '下载失败，请稍后重试。': 'Download failed. Try again later.',
    '安装失败，请稍后重试。': 'Install failed. Try again later.',
    '更新失败': 'Update failed',
    '暂时无法检查更新': 'Cannot check for updates right now',
    '正在准备重启…': 'Preparing restart…',

    // ── export result card ──
    '保存到… ↓': 'Save to… ↓',
    '选择保存位置': 'Choose where to save',
    '给 AI 读': 'For AI', '给人看': 'For people',
    '点击导出 →': 'Click to export →',

    // ── entity / redaction category labels (UI category names only) ──
    '人名': 'Names', '身份证': 'ID card', '电话': 'Phones', '地址': 'Addresses',
    '机构': 'Organisations', '案号': 'Case numbers', '金额': 'Amounts',
    '账号': 'Accounts', '证照号': 'Licence numbers', '邮箱': 'Email',
    '日期': 'Dates', '网络地址': 'IP addresses',
    '公章/印章': 'Seals', '手写签名': 'Signatures', '签署区': 'Signature blocks',
    '疑似手写': 'Handwriting', '人脸': 'Faces', '证件': 'ID documents',
    '车牌': 'Plates', '路牌': 'Road signs', '门牌/门址': 'Door addresses',
    '二维码': 'QR codes', '条形码': 'Barcodes',
    '证件头像': 'ID photos', '证件姓名': 'ID names', '证件号码': 'ID numbers',
    '证件住址': 'ID addresses', '证件签发机关': 'Issuing authorities',
    '证件有效期': 'Validity dates',
    '聊天头像': 'Chat avatars', '聊天昵称': 'Chat display names',
    '群名称': 'Group names', '聊天时间': 'Chat times', '输入框': 'Input fields',
    '店招/门头': 'Storefronts', '单位铭牌': 'Org plaques',
    '内嵌图片（敏感）': 'Embedded images', '护照号': 'Passport numbers',
    'GPS/地理坐标（正射影像）': 'GPS / coordinates',
    'GPS 位置信息': 'GPS location', 'EXIF 拍摄信息': 'EXIF',
    '文件元数据': 'File metadata',
    '大写金额': 'Amount in words', '机构名称': 'Organisation names',
    '精确时间': 'Exact times', '身份证号': 'ID numbers',
    '手机号': 'Mobile numbers', '固定电话': 'Landline numbers',
    '住址': 'Residential addresses', '注册地址': 'Registered addresses',
    '英文机构名': 'English organisation names', '医院名称': 'Hospital names',
    '律师事务所': 'Law firms', '法院/检察院': 'Courts / procuratorates',
    '合同编号': 'Contract numbers', '合同号': 'Contract numbers',
    '金额（数值）': 'Amounts (numeric)', '外币金额': 'Foreign-currency amounts',
    '银行账号': 'Bank account numbers', '银行卡号': 'Card numbers',
    '账户名称': 'Account names', '开户许可证核准号': 'Account opening permit no.',
    '纳税人识别号': 'Taxpayer IDs', '统一社会信用代码': 'Unified social credit codes',
    '工商注册号': 'Business registration numbers', '组织机构代码': 'Organisation codes',
    '营业执照编号': 'Business licence numbers', '注册资本': 'Registered capital',
    '法定代表人': 'Legal representatives', '当事人': 'Parties',
    '当事人/代理人': 'Parties / representatives', '联系人': 'Contact persons',
    '联系人姓名': 'Contact names',
    '委托诉讼代理人': 'Authorised litigation agents', '审判人员': 'Adjudicators',
    '律师执业证号': 'Practising certificate numbers',
    '发票号': 'Invoice numbers', '发票号码': 'Invoice numbers', '发票代码': 'Invoice codes',
    '电子邮箱': 'Email addresses', '日期（数值）': 'Dates (numeric)',
    '车架号 VIN': 'VINs', '车牌号': 'Plate numbers',
    '快递/物流单号': 'Courier / tracking numbers',
    '交易流水号': 'Transaction numbers', '客户号': 'Customer numbers',
    '病历号/住院号': 'Medical record / admission numbers',
    '敏感诊断': 'Sensitive diagnoses', '科室': 'Departments',
    '密钥/令牌': 'Keys / tokens', '私钥': 'Private keys',
    '社交账号': 'Social accounts', '昵称/群名': 'Nicknames / group names',
    'MAC 地址': 'MAC addresses', 'IP 地址': 'IP addresses',
    'IMEI/设备号': 'IMEI / device numbers', '设备序列号': 'Device serial numbers',
    '护照': 'Passport', '驾驶证': 'Driving licence', '营业执照': 'Business licence',
    '社保卡': 'Social security card', '工作证': 'Work permit', '居住证': 'Residence permit',
    '港澳通行证': 'HK/Macao permit', '台胞证': 'Taiwan permit',
    '外国人永居证': 'Foreign permanent-resident card', '银行卡': 'Bank card',
    '表格姓名列': 'Table: name column', '表格电话列': 'Table: phone column',
    '表格地址列': 'Table: address column', '表格金额列': 'Table: amount column',
    '表格账号列': 'Table: account column', '表格邮箱列': 'Table: email column',
    '表格证件号列': 'Table: ID-number column', '表格银行卡列': 'Table: card column',
    '表格单号列': 'Table: document-number column',
    '表格单位列': 'Table: organisation column',
    '表格联系人列': 'Table: contact column', '表格证书号列': 'Table: certificate column'
  };

  /* ─────────────── app.js interpolation: anchored patterns ─────────────── */
  // helpers used by the replacers
  const STRICT = { '宽松': 'Loose', '标准': 'Standard', '最严': 'Strict' };
  function trStrict(v) {
    const s = String(v == null ? '' : v).trim();
    return STRICT[s] || tr(s);
  }
  function trFoundList(value) {
    return String(value || '').split(' · ').map(function (seg) {
      const m = /^(.+?) × (\d+)$/.exec(seg);
      if (m) return tr(m[1]) + ' × ' + m[2];
      return tr(seg);
    }).join(' · ');
  }
  function trEta(value) {
    const v = String(value || '').trim();
    if (!v) return '';
    const m = /^(\d+)\s*(秒|分钟)$/.exec(v);
    if (!m) return ' · about ' + v;
    return ' · about ' + m[1] + (m[2] === '秒' ? ' s' : ' min') + ' left';
  }
  function trPageNote(m, page, total, eta) {
    return 'Reading page ' + page + '/' + total + ' (scan)' + trEta(eta);
  }

  const PATTERNS = [
    // ── scan progress notes that come from the backend ──
    [/^正在识别第 (\d+)\/(\d+) 页（扫描件）(?: · 约剩 (.+))?$/, (m, a, b, eta) => trPageNote(m, a, b, eta)],
    [/^已读取 (\d+)\/(\d+) 页(?: · 约剩 (.+))?$/, (m, a, b, eta) => 'Read ' + a + '/' + b + ' pages' + trEta(eta)],
    [/^正在识别第 (\d+)\/(\d+) 页(?: · 约剩 (.+))?$/, (m, a, b, eta) => 'Reading page ' + a + '/' + b + trEta(eta)],
    // ── scan log lines ──
    [/^已收下 (.+) · 开始识别$/, (m, size) => 'Received ' + tr(size) + ' · starting detection'],
    [/^正在翻阅：(.+)$/, (m, name) => 'Reading: ' + name],
    [/^翻到第 (\d+) 页$/, (m, n) => 'Page ' + n],
    [/^共 (\d+) 处，正在逐处处理$/, (m, n) => n + ' findings; processing each'],
    [/^共 (\d+) 处，按「(.+)」准备对照$/, (m, n, st) => n + ' findings; preparing compare (' + trStrict(st) + ')'],
    [/^(\d+) 处没把握，等你确认$/, (m, n) => n + ' uncertain; waiting for review'],
    [/^识别到 (.+)$/, (m, list) => 'Found ' + trFoundList(list)],
    [/^出口自检就绪 · 可以对照了$/, () => 'Output self-check ready · compare view is ready'],
    [/^严格度改为「(.+)」，重新过一遍。$/, (m, st) => 'Strictness set to ' + trStrict(st) + '; re-running.'],
    [/^证件脱敏：(.+)$/, (m, mode) => 'ID redaction: ' + tr(mode)],
    [/^精确时间模糊化：(.+)$/, (m, v) => 'Time blur: ' + tr(v)],
    [/^已处理 (\d+) \/ (\d+) 处(?: · 待确认 (\d+))?$/, (m, done, total, pend) => 'Processed ' + done + ' / ' + total + (pend ? ' · ' + pend + ' to review' : '')],
    // ── counters / chips with interpolation ──
    [/^本次任务：(.+)$/, (m, v) => 'This job: ' + tr(v)],
    [/^试用 · 剩 (\d+) 天$/, (m, n) => 'Trial · ' + n + ' days left'],
    [/^(.+) · 永久$/, (m, ed) => tr(ed) + ' · perpetual'],
    [/^(.+) · (.+) 到期$/, (m, ed, date) => tr(ed) + ' · expires ' + date],
    [/^数据隐站 · v([\d.]+)$/, (m, v) => 'Sanitized Data · v' + v],
    // ── mode switches / accept / reject ──
    [/^已切换为「涂黑」形态。这 (\d+) 处一旦涂黑，就再也找不回来了。$/, (m, n) => 'Switched to Black bar. These ' + n + ' redactions can never be recovered once blacked out.'],
    [/^涂黑版不可还原：这 (\d+) 处一旦涂黑，就再也找不回来了。$/, (m, n) => 'The black-bar copy is irreversible: these ' + n + ' redactions can never be recovered once blacked out.'],
    [/^这 (\d+) 处一旦涂黑，就再也找不回来了。$/, (m, n) => 'These ' + n + ' redactions can never be recovered once blacked out.'],
    [/^已全部接受 · 共 (\d+) 处会一起隐去。$/, (m, n) => 'All accepted · ' + n + ' redactions will be applied together.'],
    [/^已确认「(.+?)」这一处，会一起隐去。$/, (m, label) => 'Confirmed “' + tr(label) + '”; it will be redacted too.'],
    [/^已设为不脱敏：(.+?)，原文会保留。$/, (m, label) => 'Kept visible: ' + tr(label) + '. The original text stays.'],
    [/^已恢复「(.+?)」的脱敏。$/, (m, label) => 'Redaction restored for “' + tr(label) + '”.'],
    [/^「(.+?)」属于高敏感个人信息。不脱敏会保留原文，仍然继续吗？$/, (m, label) => '“' + tr(label) + '” is highly sensitive personal data. Keeping it visible exposes the original text. Continue?'],
    [/^本媒体同时包含 (.+) 类准标识符，存在组合识别风险。$/, (m, cats) => 'This medium also contains quasi-identifiers of type ' + String(cats).split(' / ').map(tr).join(' / ') + '; combined re-identification risk.'],
    // ── whole-page blackout confirmation ──
    [/^整页涂黑：这一页会全部变黑，AI 读不到任何内容，导出后不可还原。( 照片 \/ 场景图里自动识别不到的隐私内容，用这一招最稳。)?( 本页已有 (\d+) 处标记，整页涂黑会覆盖本页所有内容。)?$/, (m, photo, pub, n) => 'Black out this page: the whole page turns black, AI reads nothing, and it cannot be undone after export.' + (photo ? ' Photo / scene images that detection missed are best covered this way.' : '') + (n ? ' This page already has ' + n + ' marks; whole-page blacking covers all of them.' : '')],
    // ── rail row aria labels / titles that embed a category label ──
    [/^撤销「(.+?)」$/, (m, label) => 'Undo “' + tr(label) + '”'],
    [/^不脱敏「(.+?)」$/, (m, label) => 'Keep “' + tr(label) + '”'],
    // ── preview overlay tooltips ──
    [/^(.+)；双击不脱敏$/, (m, inner) => tr(inner) + '; double-click to keep'],
    [/^(.+?) · 原件只在本机显示$/, (m, label) => tr(label) + ' · on-device only'],
    [/^(.+?) · 换名后$/, (m, label) => tr(label) + ' · renamed'],
    [/^(.+?) · 待确认，暂未处理$/, (m, label) => tr(label) + ' · to review, not processed yet'],
    [/^图片：(.*)$/, (m, coords) => 'Image: ' + coords],
    // ── export result card ──
    [/^已生成 (.+)$/, (m, name) => 'Created ' + name],
    [/^编号　(.*)$/, (m, v) => 'Number: ' + v],
    [/^指纹　(.*)$/, (m, v) => 'Fingerprint: ' + v],
    [/^自检　已完成$/, () => 'Self-check: done'],
    [/^自检　残留 0 处$/, () => 'Self-check: 0 residual'],
    [/^自检　残留 (\d+) 处$/, (m, n) => 'Self-check: ' + n + ' residual'],
    [/^视觉残留　0 处$/, () => 'Visual residual: 0'],
    [/^视觉残留　(\d+) 处$/, (m, n) => 'Visual residual: ' + n],
    [/^内嵌媒体　(\d+) 处未处理（你已确认导出）$/, (m, n) => 'Embedded media: ' + n + ' unprocessed (you confirmed the export)'],
    [/^内嵌媒体　(\d+) 处未处理$/, (m, n) => 'Embedded media: ' + n + ' unprocessed'],
    [/^位置　(.*)$/, (m, p) => 'Location: ' + p],
    [/^另有 (\d+) 条提示$/, (m, n) => 'Plus ' + n + ' notes'],
    // ── saved-file toast ──
    [/^已保存到：(.*)$/, (m, p) => 'Saved to: ' + p],
    [/^保存失败：(.*)$/, (m, v) => 'Save failed: ' + v],
    // ── misc counted toasts ──
    [/^已补记 (\d+) 处。$/, (m, n) => 'Added ' + n + '.'],
    [/^同样内容还有 (\d+) 处，已一并处理。$/, (m, n) => 'The same content appears ' + n + ' more times; all handled.'],
    [/^这份文件有 (\d+) 条提示，出口自检时会再查一遍。$/, (m, n) => 'This file has ' + n + ' notes; the output self-check will scan again.'],
    [/^共 (\d+) 处没把握。点清单里带「待确认」的行，这一处就算确认。$/, (m, n) => n + ' items are uncertain. Click a row marked “to review” in the list to confirm it.'],
    // ── update dialog ──
    [/^发现新版本 v([\d.]+)$/, (m, v) => 'New version available v' + v],
    [/^已是最新版本 v([\d.]+)$/, (m, v) => 'Up to date · v' + v],
    [/^当前 v([\d.]+) → 新版本 v([\d.]+)(?:（(.+)）)?。 ?(.*)$/, (m, cur, next, plat, rest) => 'Current v' + cur + ' → new v' + next + (plat ? ' (' + tr(plat) + ')' : '') + '. ' + tr(rest)],
    [/^正在下载更新包… (\d+)% · (.+) \/ (.+)$/, (m, p, got, total) => 'Downloading update… ' + p + '% · ' + got + ' / ' + total],
    [/^下载完成 · (.+) · 校验通过$/, (m, size) => 'Download complete · ' + size + ' · checksum verified']
  ];

  /* ─────────────── translate one string ─────────────── */
  const MAX_LEN = 400;
  const MARKERS = ['▸ ', '· ', '✕ '];

  function translated(text) {
    if (text == null) return text;
    const raw = String(text);
    const lead = (raw.match(/^\s*/) || [''])[0];
    const trail = (raw.match(/\s*$/) || [''])[0];
    const body = raw.trim();
    if (!body || body.length > MAX_LEN) return text;
    if (Object.prototype.hasOwnProperty.call(D, body)) {
      const hit = D[body];
      if (hit != null) return lead + hit + trail;
    }
    for (let i = 0; i < PATTERNS.length; i += 1) {
      const re = PATTERNS[i][0];
      if (!re || !re.test(body)) continue;
      const rep = PATTERNS[i][1];
      const out = body.replace(re, function (match) {
        const groups = Array.prototype.slice.call(arguments, 1, arguments.length - 2);
        return rep.apply(null, [match].concat(groups));
      });
      if (out !== body) return lead + out + trail;
    }
    // "▸ note" / "· found" / "✕ error": translate the tail, keep the marker.
    for (let j = 0; j < MARKERS.length; j += 1) {
      const marker = MARKERS[j];
      if (body.indexOf(marker) !== 0) continue;
      const rest = body.slice(marker.length);
      const inner = translated(rest);
      if (inner !== rest) return lead + marker + inner + trail;
    }
    return text;
  }

  // Short alias used by the pattern replacers (function declarations hoist).
  function tr(text) {
    return translated(text);
  }

  /* ─────────────── DOM walking ─────────────── */
  // Never touch document content, file names, entity values or user data.
  const SKIP = [
    '.doc-body',            // text-layout document content
    '.mark', '.redacted',   // marked-up document text / surrogates
    '.sur-label',           // surrogate text drawn on the document
    '.raw', '.sur',         // entity value / surrogate columns in the findings rail
    '#docName', '#wbFileTabName', '.wb-filetab',  // current file name
    '#scanLines', '.scan-lines',                  // typed scan log (handled separately)
    'input', 'textarea', 'select', 'option',
    'script', 'style', 'svg'
  ].join(',');

  const ATTRS = ['title', 'aria-label', 'placeholder', 'alt'];

  function translateTextNode(node) {
    if (!node || node.nodeType !== 3) return;
    const parent = node.parentElement;
    if (!parent) return;
    if (parent.closest(SKIP) && !parent.closest('.imgblk')) return;
    const next = translated(node.nodeValue);
    if (next !== node.nodeValue) node.nodeValue = next;
  }

  function translateAttrs(el) {
    if (!el || el.nodeType !== 1) return;
    for (let i = 0; i < ATTRS.length; i += 1) {
      const name = ATTRS[i];
      if (!el.hasAttribute(name)) continue;
      const value = el.getAttribute(name);
      if (!value) continue;
      const next = translated(value);
      if (next !== value) el.setAttribute(name, next);
    }
  }

  function walk(el) {
    if (!el || el.nodeType !== 1) return;
    if (el.closest(SKIP) && !el.classList.contains('imgblk')) return;
    translateAttrs(el);
    const children = Array.prototype.slice.call(el.childNodes);
    for (let i = 0; i < children.length; i += 1) {
      const child = children[i];
      if (child.nodeType === 3) translateTextNode(child);
      else if (child.nodeType === 1) walk(child);
    }
  }

  // Scan log lines are typed one character at a time; only translate a line
  // once the caret has been removed (i.e. the line finished typing). When the
  // scan screen is already gone (app.js stops typing mid-line), force it so no
  // partially typed Chinese line is left behind.
  function fixScanLines() {
    const host = document.getElementById('scanLines');
    if (!host) return;
    const scan = document.getElementById('screen-scan');
    const force = !!scan && !scan.classList.contains('active');
    const lines = host.children;
    for (let i = 0; i < lines.length; i += 1) {
      const line = lines[i];
      if (!line || line.nodeType !== 1) continue;
      const caret = line.querySelector('.caret');
      if (caret && !force) continue;
      const current = line.textContent;
      const next = translated(current);
      if (next !== current) line.textContent = next;
      else if (force && caret) caret.remove();
    }
  }

  // File name stays as-is; the "untitled" fallback and the tab title do not.
  function fixNamesAndTitle() {
    const name = document.getElementById('docName');
    if (name && String(name.textContent).trim() === '未命名文件') name.textContent = 'Untitled file';
    const title = document.title || '';
    const m = /^(.*) · 数据隐站$/.exec(title);
    if (m) {
      const head = String(m[1]).trim() === '对照台' ? 'Compare view' : m[1];
      document.title = head + ' · Sanitized Data';
    }
  }

  /* ─────────────── observer plumbing ─────────────── */
  let scheduled = false;
  let running = false;

  function run() {
    scheduled = false;
    if (running) return;
    running = true;
    try {
      walk(document.body);
      fixScanLines();
      fixNamesAndTitle();
    } finally {
      running = false;
    }
  }

  function schedule() {
    if (scheduled) return;
    scheduled = true;
    if (typeof requestAnimationFrame === 'function') requestAnimationFrame(run);
    else setTimeout(run, 16);
  }

  // The scan log, stage line and toasts are written by app.js with complete
  // strings before they reach the DOM. Translating those three producers up
  // front keeps the typewriter effect (and the first frame of a toast) in
  // English instead of flashing Chinese until the observer catches up.
  function wrapProducers() {
    if (typeof window.logScan === 'function' && !window.logScan.__enWrapped) {
      const originalLogScan = window.logScan;
      const wrappedLogScan = function (text, opts) {
        let value = text;
        try { value = translated(String(text)); } catch (err) { value = text; }
        return originalLogScan.call(this, value, opts);
      };
      wrappedLogScan.__enWrapped = true;
      window.logScan = wrappedLogScan;
    }
    if (typeof window.setScanStage === 'function' && !window.setScanStage.__enWrapped) {
      const originalStage = window.setScanStage;
      const wrappedStage = function (text) {
        let value = text;
        try { value = translated(String(text)); } catch (err) { value = text; }
        return originalStage.call(this, value);
      };
      wrappedStage.__enWrapped = true;
      window.setScanStage = wrappedStage;
    }
    if (typeof window.toast === 'function' && !window.toast.__enWrapped) {
      const originalToast = window.toast;
      const wrappedToast = function (message, actions, ms) {
        let msg = message;
        let acts = actions;
        try {
          msg = translated(String(message));
          if (Array.isArray(actions)) {
            acts = actions.map(function (action) {
              if (action && typeof action.label === 'string') {
                return Object.assign({}, action, { label: translated(action.label) });
              }
              return action;
            });
          }
        } catch (err) { msg = message; acts = actions; }
        return originalToast.call(this, msg, acts, ms);
      };
      wrappedToast.__enWrapped = true;
      window.toast = wrappedToast;
    }
  }

  function start() {
    wrapProducers();
    run();
    if (typeof MutationObserver === 'function') {
      const observer = new MutationObserver(schedule);
      observer.observe(document.body, {
        childList: true,
        subtree: true,
        characterData: true,
        attributes: true,
        attributeFilter: ATTRS
      });
    }
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start);
  else start();
})();
