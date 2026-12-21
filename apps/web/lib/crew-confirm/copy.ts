/**
 * The words on the crew confirm page (CL1).
 *
 * Kept apart from the app's catalogue on purpose: the person looking at this
 * page has no account and no language cookie. Their language is the one the
 * producer chose for them, or the one they pick with the toggle, so the page
 * carries both languages itself and never depends on who is logged in.
 *
 * German addresses the person formally (Sie). Every message names whose
 * problem it is and what to do next (CLAUDE.md rule 17f), in the product's
 * own words: "job", "producer", never "assignment" or "link token".
 */

export type Lang = 'en' | 'de'

export interface Copy {
  title: string
  loading: string
  loadFailed: string
  hello: (name: string) => string
  askIntro: (company: string) => string
  jobHeading: string
  project: string
  stop: string
  role: string
  where: string
  openMap: string
  days: string
  callTime: (time: string) => string
  wrapTime: (time: string) => string
  /** Said once, above the Yes button, so the person knows what yes does. */
  consent: string
  yes: string
  no: string
  reasonLabel: string
  reasonHelp: string
  sendNo: string
  back: string
  changedBanner: string
  changedWhileOpen: string
  yesTitle: string
  yesBody: string
  noTitle: string
  noBody: string
  answeredOn: (when: string) => string
  addToCalendar: string
  callProducer: (name: string, phone: string) => string
  updatesOn: string
  updatesOff: string
  stopUpdates: string
  startUpdates: string
  callSheetHeading: string
  noCallSheet: string
  callSheetRevision: (n: number, when: string) => string
  downloadPdf: string
  gotIt: string
  gotItDone: string
  changeAnswer: string
  changeAnswerHelp: string
  changeNoteLabel: string
  sendChange: string
  changeSent: string
  cancelledTitle: string
  cancelledBody: (company: string) => string
  expiredTitle: string
  expiredBody: (company: string) => string
  notFoundTitle: string
  notFoundBody: string
  tooManyTitle: string
  tooManyBody: string
  retry: string
  language: string
  otherLanguageName: string
}

export const COPY: Record<Lang, Copy> = {
  en: {
    title: 'Your booking',
    loading: 'Loading your booking…',
    loadFailed: 'We could not load your booking. Please check your connection and try again.',
    hello: (name) => `Hello ${name}`,
    askIntro: (company) => `${company} would like to book you for this job. Please tell us if you can do it.`,
    jobHeading: 'The job',
    project: 'Project',
    stop: 'Part',
    role: 'Your role',
    where: 'Where',
    openMap: 'Open in map',
    days: 'Days',
    callTime: (time) => `Call ${time}`,
    wrapTime: (time) => `Wrap ${time}`,
    consent:
      'If you say yes, you are booked for these days and we will email you about this job, like the call sheet before the shoot. You can stop those emails at any time.',
    yes: 'Yes, I can do it',
    no: 'No, I cannot',
    reasonLabel: 'Why not? (optional)',
    reasonHelp: 'Your producer will see this.',
    sendNo: 'Send my answer',
    back: 'Back',
    changedBanner: 'This job changed since we first asked you. Please read the days and times again before you answer.',
    changedWhileOpen: 'This job changed while you were looking at it. Please read the details again before you answer.',
    yesTitle: 'You are booked',
    yesBody: 'Thank you. Your producer has been told. You will get emails about this job, like the call sheet before the shoot.',
    noTitle: 'You said no',
    noBody: 'Thank you for telling us. Your producer has been told.',
    answeredOn: (when) => `Answered ${when}`,
    addToCalendar: 'Add to my calendar',
    callProducer: (name, phone) => `Questions? Call ${name} on ${phone}`,
    updatesOn: 'Emails about this job are on.',
    updatesOff: 'Emails about this job are off. You will not get the call sheet automatically.',
    stopUpdates: 'Stop emails about this job',
    startUpdates: 'Send me emails about this job again',
    callSheetHeading: 'Call sheet',
    noCallSheet: 'No call sheet yet. We will email you when it is ready.',
    callSheetRevision: (n, when) => `Revision ${n}, ${when}`,
    downloadPdf: 'Open the PDF',
    gotIt: 'Got it',
    gotItDone: 'You told us you have read it.',
    changeAnswer: 'I need to change my answer',
    changeAnswerHelp: 'Tell your producer what changed. They will get back to you; this does not change your booking by itself.',
    changeNoteLabel: 'What changed? (optional)',
    sendChange: 'Tell my producer',
    changeSent: 'Your producer has been told and will get back to you.',
    cancelledTitle: 'This booking was cancelled',
    cancelledBody: (company) => `${company} has cancelled this booking. If you think this is a mistake, please contact them.`,
    expiredTitle: 'This link has expired',
    expiredBody: (company) => `Please ask ${company} to send you a new link.`,
    notFoundTitle: 'This link does not work',
    notFoundBody: 'The address may be incomplete, or your producer has sent you a newer link. Please use the latest message you received.',
    tooManyTitle: 'Too many tries',
    tooManyBody: 'Please wait a few minutes and try again, or call your producer.',
    retry: 'Try again',
    language: 'Language',
    otherLanguageName: 'Deutsch',
  },
  de: {
    title: 'Ihre Buchung',
    loading: 'Ihre Buchung wird geladen …',
    loadFailed: 'Ihre Buchung konnte nicht geladen werden. Bitte prüfen Sie Ihre Verbindung und versuchen Sie es noch einmal.',
    hello: (name) => `Hallo ${name}`,
    askIntro: (company) => `${company} möchte Sie für diesen Job buchen. Bitte sagen Sie uns, ob Sie Zeit haben.`,
    jobHeading: 'Der Job',
    project: 'Projekt',
    stop: 'Abschnitt',
    role: 'Ihre Rolle',
    where: 'Wo',
    openMap: 'In der Karte öffnen',
    days: 'Tage',
    callTime: (time) => `Call ${time}`,
    wrapTime: (time) => `Wrap ${time}`,
    consent:
      'Wenn Sie zusagen, sind Sie für diese Tage gebucht und wir schicken Ihnen E-Mails zu diesem Job, zum Beispiel das Callsheet vor dem Dreh. Diese E-Mails können Sie jederzeit abbestellen.',
    yes: 'Ja, ich habe Zeit',
    no: 'Nein, ich habe keine Zeit',
    reasonLabel: 'Warum nicht? (freiwillig)',
    reasonHelp: 'Ihre Produktionsleitung sieht diese Antwort.',
    sendNo: 'Antwort senden',
    back: 'Zurück',
    changedBanner: 'Dieser Job hat sich geändert, seit wir Sie gefragt haben. Bitte lesen Sie Tage und Zeiten noch einmal, bevor Sie antworten.',
    changedWhileOpen: 'Dieser Job hat sich geändert, während Sie ihn angesehen haben. Bitte lesen Sie die Angaben noch einmal, bevor Sie antworten.',
    yesTitle: 'Sie sind gebucht',
    yesBody: 'Danke. Ihre Produktionsleitung weiß Bescheid. Sie bekommen E-Mails zu diesem Job, zum Beispiel das Callsheet vor dem Dreh.',
    noTitle: 'Sie haben abgesagt',
    noBody: 'Danke für Ihre Rückmeldung. Ihre Produktionsleitung weiß Bescheid.',
    answeredOn: (when) => `Beantwortet am ${when}`,
    addToCalendar: 'In meinen Kalender eintragen',
    callProducer: (name, phone) => `Fragen? Rufen Sie ${name} an: ${phone}`,
    updatesOn: 'E-Mails zu diesem Job sind eingeschaltet.',
    updatesOff: 'E-Mails zu diesem Job sind ausgeschaltet. Sie bekommen das Callsheet nicht automatisch.',
    stopUpdates: 'E-Mails zu diesem Job abbestellen',
    startUpdates: 'E-Mails zu diesem Job wieder erhalten',
    callSheetHeading: 'Call Sheet',
    noCallSheet: 'Noch kein Call Sheet. Wir schicken Ihnen eine E-Mail, sobald es fertig ist.',
    callSheetRevision: (n, when) => `Revision ${n}, ${when}`,
    downloadPdf: 'PDF öffnen',
    gotIt: 'Verstanden',
    gotItDone: 'Sie haben uns bestätigt, dass Sie es gelesen haben.',
    changeAnswer: 'Ich muss meine Antwort ändern',
    changeAnswerHelp: 'Sagen Sie Ihrer Produktionsleitung, was sich geändert hat. Sie meldet sich bei Ihnen; Ihre Buchung ändert sich dadurch noch nicht.',
    changeNoteLabel: 'Was hat sich geändert? (freiwillig)',
    sendChange: 'Produktionsleitung informieren',
    changeSent: 'Ihre Produktionsleitung weiß Bescheid und meldet sich bei Ihnen.',
    cancelledTitle: 'Diese Buchung wurde storniert',
    cancelledBody: (company) => `${company} hat diese Buchung storniert. Wenn Sie glauben, dass das ein Irrtum ist, melden Sie sich bitte dort.`,
    expiredTitle: 'Dieser Link ist abgelaufen',
    expiredBody: (company) => `Bitte bitten Sie ${company}, Ihnen einen neuen Link zu schicken.`,
    notFoundTitle: 'Dieser Link funktioniert nicht',
    notFoundBody: 'Die Adresse ist vielleicht unvollständig, oder Ihre Produktionsleitung hat Ihnen einen neueren Link geschickt. Bitte verwenden Sie die letzte Nachricht, die Sie bekommen haben.',
    tooManyTitle: 'Zu viele Versuche',
    tooManyBody: 'Bitte warten Sie ein paar Minuten und versuchen Sie es noch einmal, oder rufen Sie Ihre Produktionsleitung an.',
    retry: 'Noch einmal versuchen',
    language: 'Sprache',
    otherLanguageName: 'English',
  },
}

export function otherLang(lang: Lang): Lang {
  return lang === 'en' ? 'de' : 'en'
}

export function isLang(value: unknown): value is Lang {
  return value === 'en' || value === 'de'
}
