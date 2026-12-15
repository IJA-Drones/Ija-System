// Some account names were registered as “Dev Ana” or “Operacional - UVIS Centro”.
// Strip a known title only at a word boundary, never from the middle of a name.
const title = /^(?:dev|desenvolvedora?|admin(?:istradora?)?|diretora?|piloto(?: agro)?|supervisora?(?: (?:de )?veículos)?|coordenadora?|agente de endemias|ortomosaicos?|manuten[cç][aã]o|operacional|financeiro|usu[aá]rio financeiro|gestora? de ti)(?:\s*[-:–—|]\s*|\s+|$)/iu;
const shared = new Set(['uvis', 'equipe_uvis', 'equipe_oceano', 'regional', 'covisa', 'cioest']);
const unitPrefix = /^(?:UVIS|prefeitura(?: municipal)?(?: de| do| da)?|equipe)\s+(?=\p{L})/iu;
const clean = text => (text || '').trim().replace(/\s+/g, ' ');

export function presenceNames(rawName, role, login, id) {
  const profile = clean(role).toLowerCase();
  const original = clean(rawName);
  const account = clean(login);
  const collective = shared.has(profile);
  // A department account identifies the area. Its role stays in the profile column.
  if (/^gestora? de ti e /iu.test(original)) {
    const department = original.replace(/^gestora? de /iu, '');
    return {name: department, label: department};
  }
  const name = original.replace(title, '').trim();
  if (!name || name === '-' || (!collective && name.toLowerCase() === profile)) {
    const namedLogin = account && account !== '-' && !/^simulação \d+$/i.test(account)
      && account.toLowerCase() !== profile && account.toLowerCase() !== original.toLowerCase();
    const identifier = namedLogin ? account : 'Conta ' + id;
    return {name: identifier, label: identifier};
  }
  if (collective) {
    const label = name.replace(unitPrefix, '');
    return {name, label};
  }
  return {name, label: name.split(' ')[0]};
}
