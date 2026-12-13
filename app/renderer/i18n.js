// UI language = the reader's language setting (settings.show, default 中文), the same one captions, cards and notes use.
// Static page text is translated by exact match at load; strings built in JS go through L(). Switching language reloads the windows.
const LANG = window.mc.lang
const ZH = {
  // main window
  'Meeting Copilot': '会议助手', 'Minimise': '最小化', 'Maximise': '最大化', 'Close': '关闭',
  'Open meeting bar': '打开会议栏', 'Recording': '录音中', 'Stop': '停止',
  'Ask': '问答', 'Prep': '会前准备', 'Meetings': '会议', 'Knowledge': '知识库', 'Settings': '设置',
  'Connecting…': '连接中…', 'Server connected': '服务器已连接', 'Server offline': '服务器离线',
  'Documents Ask and the copilot can answer from': '问答和会中助手可引用的资料',
  'Ask your meetings': '问问你的会议', 'Search everything said in your meetings and your prep documents.': '搜索所有会议里说过的话和你的准备资料。',
  'Ask anything about your meetings or docs…': '关于会议或资料，随便问…', 'Send': '发送',
  'Searching your meetings and docs…': '正在搜索会议和资料…', "Couldn't reach the server.": '连不上服务器。',
  'New chat': '新对话', 'Clear this conversation and start again': '清空对话，重新开始',
  'Can we deploy on-prem?': '能本地部署吗？', 'How long is the PoC?': 'PoC 要多久？', 'What did we promise the customer?': '我们答应了客户什么？',
  'Doc': '资料', 'at': '于',
  // prep
  'Plan your next meeting. During it, open the Brief from the caption bar: the agenda ticks off as you cover each topic.':
    '规划下一场会议。会中从字幕栏打开简报：每讲完一个议题，议程会自动勾掉。',
  'Meeting': '会议', 'Agenda': '议程', 'e.g. Bank Negara - on-prem follow-up': '例如：Bank Negara 本地部署跟进会',
  'One topic per line\nYear-2 pricing\nOn-prem timeline': '每行一个议题\n第二年报价\n本地部署时间表',
  'Create brief': '生成简报', 'Regenerate': '重新生成', 'Clear': '清空', 'Creating brief…': '正在生成简报…', 'Saved': '已保存',
  'Server not reachable': '服务器连不上', 'Server not reachable.': '服务器连不上。',
  'Still open from earlier meetings': '之前会议的待办', 'Still open': '待跟进', 'Watch out': '注意',
  'Nothing open. Action items from your meetings show up here until you tick them.': '没有待办。会议里的行动项会显示在这里，直到你勾掉。',
  'Done': '完成', 'Open the meeting': '打开会议', 'Open': '打开', 'due': '截止',
  // meetings
  'Import': '导入', 'Audio or video recording': '音频或视频录音', 'No meetings yet': '还没有会议', 'processing': '处理中', 'failed': '失败',
  'Delete': '删除', 'Delete?': '删除？', 'Cancel': '取消', 'Server unreachable': '服务器连不上',
  'Nothing recorded yet': '还没有录音', 'Open the meeting bar and press Start when your meeting begins, or drop a recording here.': '会议开始时打开会议栏点“开始”，或把录音拖到这里。',
  'This meeting is not on this computer': '这场会议不在这台电脑上', 'It was recorded elsewhere; it is still searchable in Ask.': '它是在别处录的，仍可在问答里搜索。',
  'Working out who said what…': '正在区分说话人…', 'About 1 minute per 10 minutes of audio.': '每 10 分钟录音约需 1 分钟。',
  'Speaker split failed': '说话人区分失败', 'No transcript yet.': '还没有转写。', 'Try again': '重试',
  'Show files': '显示文件', 'speakers': '位发言人', 'Speakers': '发言人', 'add name': '添加名字', 'of talk time': '的发言时长',
  'Click to hear · double-click to edit': '单击播放 · 双击编辑',
  'Write the notes and email again from the transcript; your changes are replaced': '按转写重新写纪要和邮件；你的修改会被覆盖',
  'Clean': '整理版', 'Verbatim': '原话', 'Show the cleaned-up text': '显示整理后的文字', 'Show it word for word, as it was heard': '逐字显示，和听到的一样',
  'Clean up': '整理', 'Drops filler words and fixes punctuation. The word-for-word version is kept.': '去掉口头禅、修正标点。逐字版保留。',
  'Cleaning up…': '整理中…', 'Couldn’t clean up - try again': '整理失败，请重试',
  'Transcript': '转写', 'Notes': '纪要', 'Writing notes…': '正在写纪要…', 'Couldn’t write notes': '纪要生成失败',
  'Play from here': '从这里播放', 'None': '无', 'Decisions': '决定', 'Action items': '行动项',
  'Minutes email': '会议纪要邮件', 'Draft ready to send': '草稿已备好', 'Show': '展开', 'Hide': '收起',
  'Undo the last change': '撤销上次修改', 'Copy': '复制', 'Copied': '已复制', 'Open in your email app': '在邮件应用中打开', 'Apply': '应用',
  'Tell it what to change - e.g. shorter, add next steps, in Chinese': '告诉它怎么改，例如：短一点、加上下一步、改成英文',
  'Couldn’t apply that - try again': '没改成，请重试', 'Minutes': '会议纪要',
  // knowledge
  'Prep material the copilot can answer from: during meetings and in Ask. Meetings are added automatically after recording.':
    '会中助手和问答可引用的准备资料。会议录完后会自动加入。',
  'PDF, Word, PowerPoint, text or markdown · up to 50 MB': 'PDF、Word、PowerPoint、文本或 Markdown · 最大 50 MB',
  'Upload': '上传', 'Remove': '移除', 'No documents yet.': '还没有资料。', 'documents': '份资料', 'document': '份资料',
  'passages': '段', 'ready': '已就绪', 'Reading and indexing…': '正在读取和索引…',
  // settings
  'Language': '语言', 'Captions, cards, notes and this window': '字幕、提示卡、纪要和本窗口',
  'Listen to': '收听', 'Microphone': '麦克风', 'The room, and you': '会议室和你',
  'Computer sound': '电脑声音', 'The other side of a Teams, WeLink or Zoom call': 'Teams、WeLink 或 Zoom 通话的对方',
  'Names & jargon': '人名和术语', 'One per line, up to 20. Helps the speaker split spell people, products and project codes right.':
    '每行一个，最多 20 个。帮助转写写对人名、产品和项目代号。',
  'Save': '保存', 'Voices': '声纹',
  'Name a speaker in a meeting and later meetings recognise their voice. Voiceprints stay on your server.': '在会议里给发言人起名后，以后的会议会认出这个声音。声纹只存在你的服务器上。',
  'None yet.': '还没有。', 'Forget this voice': '忘掉这个声音', 'Shortcuts': '快捷键',
  'Start / stop live captions': '开始 / 停止实时字幕', 'Hide / show the captions': '隐藏 / 显示字幕',
  // caption bar + floating panels
  'Meeting Copilot · Captions': '会议助手 · 字幕', 'Meeting Copilot · Panel': '会议助手 · 面板',
  'Suggested answer': '建议回答', 'Heads-up': '注意', 'Not covered yet': '还没讲到', 'You could ask': '可以问', 'Still open from before': '之前的待办',
  'Dismiss': '关闭', 'TEXT SIZE': '字号', 'Opacity': '透明度', 'Open Meeting Copilot': '打开会议助手',
  'Stop (Ctrl+Shift+R)': '停止 (Ctrl+Shift+R)', 'Live captions': '实时字幕', 'Start': '开始', 'Start (Ctrl + Shift + R)': '开始 (Ctrl + Shift + R)',
  'Suggestions (floating window)': '建议（浮窗）', 'Brief and agenda (floating window)': '简报和议程（浮窗）',
  'Hide captions (Ctrl + Shift + H) · bring back from the tray icon': '隐藏字幕 (Ctrl + Shift + H) · 从托盘图标找回',
  'Listening…': '正在聆听…', 'From': '来自', 'Could not open audio:': '无法打开音频：', 'Turn on a microphone or computer sound in Settings': '请在设置里打开麦克风或电脑声音',
  'Saved · working out who said what…': '已保存 · 正在区分说话人…', 'Transcript ready': '转写已完成', 'Speaker split failed · recording saved': '说话人区分失败 · 录音已保存',
  'Suggestions': '建议', 'Brief': '简报', 'of': '/', 'No plan yet. Add one on the Prep page.': '还没有计划。去“会前准备”页添加。',
  'Answers, heads-ups and questions to ask will appear here.': '建议回答、注意事项和可以问的问题会出现在这里。',
}
const L = s => LANG === 'zh' ? ZH[s] ?? s : s
document.documentElement.lang = LANG === 'zh' ? 'zh-CN' : 'en'
document.title = L(document.title)
if (LANG === 'zh') { // static text: whole text nodes and placeholder/title attributes that match a key exactly
  const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT)
  for (let n; (n = w.nextNode());) { const k = n.nodeValue.trim(); if (ZH[k]) n.nodeValue = n.nodeValue.replace(k, ZH[k]) }
  document.querySelectorAll('[placeholder],[title]').forEach(el => { for (const a of ['placeholder', 'title']) if (ZH[el.getAttribute(a)]) el.setAttribute(a, ZH[el.getAttribute(a)]) })
}
