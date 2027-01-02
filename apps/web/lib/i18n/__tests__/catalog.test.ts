import { describe, it, expect } from 'vitest'
import en from '../messages/en.json'
import de from '../messages/de.json'
import { DU_SUFFIX, LOCALES, placeholdersOf, translate, type Messages } from '..'
import { loadMessages } from '../catalog'

const english = en as Messages
const german = de as Messages

describe('message catalogues', () => {
  const duKeys = Object.keys(german).filter((key) => key.endsWith(DU_SUFFIX))

  it('German has every key English has, and nothing English lacks (besides du wording)', () => {
    const missing = Object.keys(english).filter((key) => !(key in german))
    const extra = Object.keys(german).filter(
      (key) => !key.endsWith(DU_SUFFIX) && !(key in english),
    )
    expect({ missing, extra }).toEqual({ missing: [], extra: [] })
  })

  it('no message is empty in either language', () => {
    for (const [name, catalogue] of [['en', english], ['de', german]] as const) {
      const empty = Object.entries(catalogue)
        .filter(([, text]) => text.trim() === '')
        .map(([key]) => `${name}:${key}`)
      expect(empty).toEqual([])
    }
  })

  it('a translation keeps the placeholders of its original', () => {
    const wrong = Object.keys(english)
      .filter((key) => key in german)
      .filter(
        (key) =>
          JSON.stringify(placeholdersOf(english[key])) !==
          JSON.stringify(placeholdersOf(german[key])),
      )
    expect(wrong).toEqual([])
  })

  it('a du wording belongs to a Sie message, differs from it and keeps its placeholders', () => {
    expect(duKeys.length).toBeGreaterThan(0)
    for (const key of duKeys) {
      const base = key.slice(0, -DU_SUFFIX.length)
      expect(german[base], `${key} has no Sie message`).toBeDefined()
      expect(german[key], `${key} is the same as Sie`).not.toBe(german[base])
      expect(placeholdersOf(german[key])).toEqual(placeholdersOf(german[base]))
    }
    expect(Object.keys(english).filter((key) => key.endsWith(DU_SUFFIX))).toEqual([])
  })

  it('the Sie wording never says du, and the du wording never says Sie', () => {
    const informal = /\b(du|dein\w*|dich|dir)\b/i
    const formal = /\b(Sie|Ihr\w*|Ihnen)\b/
    // The question that sets the choice names both words on purpose.
    const sayingBoth = (key: string) => key.startsWith('appearance.formality')
    const wrongSie = Object.keys(german)
      .filter((key) => !key.endsWith(DU_SUFFIX) && !sayingBoth(key) && informal.test(german[key]))
    const wrongDu = duKeys.filter((key) => formal.test(german[key]))
    expect({ wrongSie, wrongDu }).toEqual({ wrongSie: [], wrongDu: [] })
  })

  it('a plural message has an "other" form in both languages', () => {
    for (const catalogue of [english, german]) {
      const bases = Object.keys(catalogue)
        .map((key) => key.match(/^(.*)_(zero|one|two|few|many)$/)?.[1])
        .filter((base): base is string => Boolean(base))
      for (const base of bases) expect(catalogue[`${base}_other`]).toBeDefined()
    }
  })

  it('loads the catalogue of each language the app offers', async () => {
    for (const locale of LOCALES) {
      const loaded = await loadMessages(locale)
      expect(loaded['nav.dashboard']).toBe(locale === 'de' ? 'Übersicht' : 'Dashboard')
    }
  })

  it('a German screen text is really German, not the English left in place', () => {
    // Texts that are the same in both languages on purpose (a brand, a loan
    // word) are listed; anything else equal to its English original is a
    // translation somebody forgot.
    const sameOnPurpose = new Set([
      'cal.caldav.kind.icloud', 'cal.caldav.kind.nextcloud', // Brand names
      'maps.osm', 'maps.google', // Brand names
      'cs.wx.show.wind', 'cb.wx.wind', // Wind
      'pn.layerGear', 'pn.entry.ok', // Equipment
      
      'bp.stopIn', 
      
      
      'dz.doc.layout', 'dz.use.other', // Layout; a pattern with no words
      'dz.m.block.logo', 'dz.m.align', 'dz.m.width.computer', 'po.pdf', 'po.texts.standard', 'dn.pdf', 'dn.standard', 'oc.pdf', 'oc.standard', 'ov.letter.standard', 'lt.pdf', 'lt.standard', // Logo, Position, Computer, PDF
      'dtx.name', 'dz.doc.logo.title', 'dz.doc.logo.zoom', 'dz.b.container', 'dz.b.horizontal', 'dz.b.logo', 'dz.b.phName', 'dz.b.position', 'dz.b.text', 'dz.b.unitMm', 'dz.doc.theme', 'dz.doc.titleStandard', 'dz.e.theme', 'dz.r.link', 'dz.s.col.call', 'dz.s.col.hotel', 'dz.s.col.name', 'dz.s.col.position', 'dz.s.col.wrap', 'dz.s.hotels', 'dz.s.kt.kt_wrap', 'dz.s.tbd', 'dz.s.tbdAria', 
      'dz.block.container', 'dz.block.hotels', 'dz.name', 'dz.palette.text', 'dz.t.title', 'dz.tab.themes', 
      'br.c.textPrimary', 'br.fav.title', 'br.logo.title', 
      'es.port', 'es.region', 'es.sec.starttls.label', 'ml.col.detail', 
      'adm.col.status', 'adm.group.admins', 'adm.role.admin', 'adm.tab.system', 
       'tx.codeOptional', 'tx.intro1', 'tx.name', 'tx.tab.codes',
      
      'mb.h.crew', 'mb.h.person', 'mb.name', 'mb.optional', 'mb.title',  'tc.crew',
      'ba.bank', 'ba.optional', 'cg.f.website', 'cg.h.legal_form', 'ns.name', 
      'cgp.name', 'cim.crew', 'cim.h.name', 'cim.title', 'cun.optional', 'gim.h.name', 
      'bkg.status', 
      'cpp.name', 'cpp.team',  'ut.t.status',
      'cit.f.title', 'cit.tab.details', 
      'cat.set.import', 'cat.tab.equipment', 'cil.col.name', 'cil.col.status', 'cnf.optional', 'cnp.optional', 'gc.title', 
      
      'bs.h.name', 
      
      'bx.col.status', 'qc.optional', 
      'bt.f.code', 'bt.l.status', 'bt.phase', 
      
      'bi.col.detail', 
      'bg.budget', 'bg.nav', 'bg.top.code', 'receipts.book.budget', 
      
      'dl.c.feedback', 'dl.format', 'dl.name', 'dl.optional', 
      'cb.call', 'cb.wrap', 
      'cs.via.whatsapp', 
      'cs.col.name', 'cs.d.layout',
      'lf.name', 'lf.use.hotel', 'lf.use.restaurant', 'lf.website', 'lm.coordinates', 'lm.name', 'lm.radioAria', 'pl.details', 'pl.sec.hotel', 'pl.sec.restaurant',
      'ca.cellAria', 'ca.dialogAria', 'ca.name', 'ca.person',
      'tt.col.person', 'tt.ot.person',
      'sc.hotel', 'sc.sort.name', 'sc.title', 'sg.sort.name', 'sp.chipAria',
      'cd.b.name', 'cd.b.position',
      'ct.h.name', 'ct.h.position',
      'ct.crew.colName', 'ct.crew.kindTeam', 'ct.crew.sort.-name', 'ct.crew.sort.name', 'ct.crew.toolbar', 'ct.imp.colName', 'ct.team',
      'ct.col.name', 'ct.new.name', 'ct.new.orgAria', 'ct.new.orgOptional', 'ct.new.position', 'ct.new.positionAria', 'ct.new.row.position', 'ct.new.titleHint', 'ct.role.crew', 'ct.role.partner', 'ct.tab.crew', 'ct.type.organisation', 'ct.type.person',
      'crumb.branding', 'settings.nav.branding',
      'crumb.design', 'settings.nav.design', 'crumb.budgets', 'crumb.equipment',
      'crumb.import', 'crumb.members', 'settings.nav.team', 'appearance.themeSystem',
      'nav.collapseShort', 'palette.groupNavigation', 'palette.title', 'setup.optional',
      'qe.cc', 'inv.xrechnungXml', 'ql.colName', 'ql.unit.km', 'projects.colName', 'projects.colStatus', 'projects.colBudgets', 'projects.fName',
      'projects.fStatus', 'projects.tab.crew', 'projects.tab.budgets',
      'docs.colBudget', 'docs.colStatus', 'docs.colVersion', 'docs.optional',
      'quote.details', 'quote.versionLabel', 'qd.versionPart',
      'dashboard.widgetTodos', 'dashboard.calDay', 'dashboard.widgetForProject',
      // Company calendars: "Equipment" and "Crew" are the German words too.
      'dashboard.choiceEquipment', 'dashboard.calLegendCrew', 'dashboard.calLegendGear',
      // Multi-stop projects: "Name", "Status" and the placeholders that are the stop's own word.
      // Documents: "Version 2", "Name" and "Admin" are the German words too.
      'vault.versionNo', 'vault.field.name', 'vault.role.admin', 'vault.kinds.standard',
      'stops.default.word', 'stops.default.words', 'stops.nameLabel', 'stops.title', 'stops.status', 'stops.stopColumn', 'bp.stopIn',
    ])
    const untranslated = Object.keys(english).filter(
      (key) => !sameOnPurpose.has(key) && english[key] === german[key],
    )
    expect(untranslated).toEqual([])
  })

  it('a key that does not exist comes back as itself, never blank', () => {
    expect(translate('de', german, 'no.such.key')).toBe('no.such.key')
  })
})
