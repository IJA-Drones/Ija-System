// The floor, furniture, labels and walking paths use one orthographic camera.
export const WIDTH = 3392;
export const YARD_OFFSET = 8;
export const HEIGHT = 1540;
export const COL = 9;
export const ROW = 10;
export const SPINE = 29;
export const GATE = 44.5;
export const project = (x, y, z = 0) => [96 + (x+y)*24, 120 + (58-x+y)*12 - z*28];

const plan = [
  ['reports', 'Relatórios', 'report', 'sede'],
  ['orders', 'Ordens de serviço', 'report', 'campo'],
  ['agenda', 'Agenda', 'book', 'campo'],
  ['operations', 'Operações', 'map', 'sede'],
  ['flights', 'Controle de voo', 'screen', 'campo'],

  ['clients', 'Clientes', 'phone', 'gestao'],
  ['admin', 'Administração', 'screen', 'gestao'],
  ['documents', 'Documentos', 'report', 'gestao'],
  ['repair', 'Manutenção', 'repair', 'sede'],
  ['fleet', 'Frota', 'repair', 'campo'],

  ['tech', 'Tecnologia', 'screen', 'sede'],
  ['support', 'Suporte', 'phone', 'gestao'],
  ['training', 'Treinamentos', 'book', 'gestao'],
  ['team', 'Equipe', 'coffee', 'sede'],
  ['stock', 'Estoque', 'box', 'campo'],

  ['surveillance', 'Vigilância', 'map', 'saude'],
  ['lab', 'LarvaScan', 'screen', 'saude'],
  ['health', 'Relatos de saúde', 'report', 'saude'],
  ['contracts', 'Contratos', 'report', 'financeiro'],
  ['accounts', 'Contas', 'report', 'financeiro'],

  ['complaints', 'Denúncias', 'phone', 'saude'],
  ['portal', 'Portal do cidadão', 'book', 'saude'],
  ['receipts', 'Comprovantes', 'book', 'financeiro'],
  ['banking', 'Caixa e bancos', 'screen', 'financeiro'],
  ['finance', 'Financeiro', 'screen', 'financeiro'],
];

export const stations = plan.map(([key, name, activity, theme], i) => {
  const col = i % 5;
  const span = col < 3 ? COL : COL*1.5;
  const x = col < 3 ? col*COL : 31 + (col-3)*span;
  const y = Math.floor(i / 5)*ROW;
  return {
    key, name, theme, activity, x, y, span,
    label: project(x+4.5,y+1,2.8),
    floor: project(x+3.8,y+4.9),
    path: [project(x+3.8,y+8.5), project(SPINE,y+8.5)],
    aisle: y+8.5,
  };
});

export const farmStations = [
  ['agro_sales', 'Sede da fazenda', 'phone', 22,-14,-13],
  ['agro_maps', 'Mapeamento de talhões', 'map', 35,-14,-13],
  ['agro_fleet', 'Máquinas agrícolas', 'repair', 35,-6.5,-4.6],
  ['agro_orders', 'Ordens de serviço Agro', 'report', 23,-6.5,-4.6],
  ['agro_team', 'Equipe Agro', 'coffee', 28.7,-16,-13],
].map(([key,name,activity,x,y,aisle]) => ({
  key, name, activity, theme:'agro', x, y, aisle,
  floor: project(x,y), label: project(x,y,5),
  path: [project(x,aisle), project(SPINE,aisle)],
}));

export const hall = {
  key: 'hall', name: 'Hall de entrada', activity: 'welcome',
  label: project(23,56,-.85), floor: project(SPINE,43),
  path: [project(SPINE,45)],
};
export const yard = {
  key: 'yard', name: 'Pátio de voos', activity: 'fly',
  label: project(40,72+YARD_OFFSET,-.95), floor: project(GATE,58+YARD_OFFSET),
  path: [project(GATE,48.5),project(SPINE,48.5)], aisle: 48.5,
};
export const rooms = new Map([...stations, ...farmStations, hall, yard].map(room => [room.key, room]));
export const entrance = [project(SPINE,49), project(SPINE,51), project(SPINE,56)];
export const doorway = project(SPINE,50);

// Opposite halves of a shared aisle connect directly, with no detour to the hall.
export function betweenRooms(from, to) {
  if (from.aisle && from.aisle === to.aisle) return [from.path[0], to.path[0]];
  return [...from.path, ...to.path.slice().reverse()];
}

export function guestPosition(room, count, index) {
  const offset = index - (count-1)/2;
  if (room === hall) return project(SPINE, 43 + offset*4.3);
  if (room === yard) return project(GATE + offset*3.5, 58 + YARD_OFFSET + offset*2);
  if (room.theme === 'agro') return project(room.x + offset*2.45, room.y + offset*1.25);
  return project(room.x + 3.8 + offset*3.15, room.y + 4.9 + offset*1.23);
}

export function roomFor(key, avatar) {
  if (key === 'flights' && avatar === 'pilot') return yard;
  return rooms.get(key) || hall;
}
