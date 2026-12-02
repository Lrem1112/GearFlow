export type IconName =
  | 'alert'
  | 'arrow-right'
  | 'bell'
  | 'box'
  | 'calendar'
  | 'camera'
  | 'check'
  | 'chevron-down'
  | 'chevron-right'
  | 'clock'
  | 'close'
  | 'eye'
  | 'inbox'
  | 'info'
  | 'lock'
  | 'logout'
  | 'menu'
  | 'plus'
  | 'reset'
  | 'search'
  | 'shield'
  | 'user'

export interface IconDefinition {
  paths: string[]
}

/** One drawn stroke family: 24×24, 1.5 stroke, round caps. No emoji, no icon font. */
export const ICONS: Record<IconName, IconDefinition> = {
  alert: { paths: ['M12 4 2.8 19.2h18.4L12 4Z', 'M12 9.6v4', 'M12 16.4h.01'] },
  'arrow-right': { paths: ['M4 12h15', 'M13 6l6 6-6 6'] },
  bell: { paths: ['M12 3a5 5 0 0 0-5 5v3l-2 3h14l-2-3V8a5 5 0 0 0-5-5Z', 'M10 18a2 2 0 0 0 4 0'] },
  box: { paths: ['M4 8l8-4 8 4v8l-8 4-8-4V8Z', 'M4 8l8 4 8-4', 'M12 12v8'] },
  calendar: { paths: ['M4 6h16v14H4V6Z', 'M4 10h16', 'M8 4v4', 'M16 4v4'] },
  camera: { paths: ['M4 8h4l1.5-2h5L16 8h4v11H4V8Z', 'M12 16.5a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7Z'] },
  check: { paths: ['M5 12.5l4.5 4.5L19 7.5'] },
  'chevron-down': { paths: ['M6 9l6 6 6-6'] },
  'chevron-right': { paths: ['M9 6l6 6-6 6'] },
  clock: { paths: ['M12 4a8 8 0 1 0 0 16 8 8 0 0 0 0-16Z', 'M12 8v4.5l3 2'] },
  close: { paths: ['M6 6l12 12', 'M18 6L6 18'] },
  eye: { paths: ['M2.5 12S6 6.5 12 6.5 21.5 12 21.5 12 18 17.5 12 17.5 2.5 12 2.5 12Z', 'M12 9.5a2.5 2.5 0 1 0 0 5 2.5 2.5 0 0 0 0-5Z'] },
  inbox: { paths: ['M4 13l2-7h12l2 7v6H4v-6Z', 'M4 13h5l1 2h4l1-2h5'] },
  info: { paths: ['M12 4a8 8 0 1 0 0 16 8 8 0 0 0 0-16Z', 'M12 11v5', 'M12 8h.01'] },
  lock: { paths: ['M6 11h12v9H6v-9Z', 'M8.5 11V8a3.5 3.5 0 0 1 7 0v3'] },
  logout: { paths: ['M14 4h4v16h-4', 'M11 8l-4 4 4 4', 'M7 12h8'] },
  menu: { paths: ['M4 7h16', 'M4 12h16', 'M4 17h16'] },
  plus: { paths: ['M12 5v14', 'M5 12h14'] },
  reset: { paths: ['M4 5v5h5', 'M5.5 15a7 7 0 1 0 1-7.4L4 10'] },
  search: { paths: ['M11 4a7 7 0 1 0 0 14 7 7 0 0 0 0-14Z', 'M16.2 16.2 21 21'] },
  shield: { paths: ['M12 3l7 3v6c0 4-3 7-7 9-4-2-7-5-7-9V6l7-3Z'] },
  user: { paths: ['M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8Z', 'M4.5 20a7.5 7.5 0 0 1 15 0'] },
}
