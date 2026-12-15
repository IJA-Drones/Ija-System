// Coordinates are in room units. The camera sees the left end and front of each object.
export function furnishOperations(room, tools) {
  const { polygon, top, front, side, box, wood, metal, dark, paper, drawers, monitor, plant, chair, desk } = tools;
  const ink = '#273849';
  const teal = ['#82beb9', '#46888d', '#346370'];
  const orange = ['#efac58', '#d56b34', '#a34d33'];
  const tags = ['#61b6a4', '#efa155', '#d47162', '#6699cc', '#9d87bc'];

  function documents(x, y, z, color) {
    box(x, y, z, .91, .75, .1, ...paper);
    top(x + .08, y + .07, z + .11, .72, .13, color, null);
    for (let i = 0; i < 3; i++) {
      top(x + .08, y + .29 + i * .13, z + .11, .58 - i * .08, .05, '#9d9e93', null);
    }
  }

  function pens(x, y, z) {
    box(x, y, z, .36, .34, .35, ...dark);
    for (let i = 0; i < 3; i++) {
      front(x + .04 + .11 * i, y + .18, z + .35, .075, .23 + (i % 2) * .12, tags[i], null);
    }
  }

  function binders(x, y, z, count) {
    for (let i = count - 1; i >= 0; i--) {
      const left = x + i * .24;
      const height = .68 + (i % 3) * .07;
      box(left, y, z, .23, .52, height, '#f3dec4', tags[i % tags.length], '#445976');
      front(left + .06, y + .53, z + height - .25, .12, .16, '#fff6e4', null);
    }
  }

  function worktop(x, y, width, depth, finish) {
    top(x - .08, y + .13, .01, width, depth, '#23355030', null);
    for (const left of [x + width - .38, x + .14]) {
      box(left, y + .1, 0, .24, depth - .2, .92, ...dark);
    }
    box(x, y, .92, width, depth, .15, ...finish);
  }

  function ring(cx, cy, cz, radius, color, plane = 'top', edge = ink) {
    const vertices = [];
    for (let i = 0; i < 12; i++) {
      const angle = i * Math.PI / 6;
      const x = cx + Math.cos(angle) * radius;
      const delta = Math.sin(angle) * radius;
      vertices.push(plane === 'top' ? [x, cy + delta, cz] : [x, cy, cz + delta]);
    }
    polygon(vertices, color, edge);
  }

  function quadcopter(x, y, z) {
    for (const dx of [-.65, .65]) {
      for (const dy of [-.46, .46]) {
        polygon([[x - .1,y,z], [x + dx,y + dy,z], [x + .1,y,z]], '#bcced5');
        ring(x + dx, y + dy, z + .07, .32, '#c2e5e587', 'top', '#354957');
        ring(x + dx, y + dy, z + .09, .09, '#223644', 'top', null);
      }
    }
    box(x - .32, y - .25, z - .1, .64, .5, .29, '#e7ecdc', '#96afbc', '#718399');
    box(x - .14, y + .17, z - .2, .28, .21, .21, ...dark);
    front(x - .07, y + .39, z - .17, .14, .11, '#66e4e2', null);
  }

  switch (room) {
    case 'reports':
      drawers(5.68, .58, 1.5);
      binders(5.74, .81, 1.5, 4);
      desk(.6, .46);
      binders(3.95, .59, 1.07, 4);
      pens(3.32, .67, 1.07);
      documents(3.77, 1.34, 1.07, tags[1]);
      documents(3.65, 1.42, 1.17, tags[3]);
      documents(2.62, 1.28, 1.07, tags[0]);
      monitor(.85, .62);
      chair(2.02, 3.35);
      break;

    case 'tech':
      for (const x of [5.95, 4.72]) {
        box(x, .51, 0, 1.08, 1.32, 2.16, ...dark);
        for (let i = 0; i < 6; i++) {
          const z = .12 + i * .32;
          front(x + .08, 1.84, z, .92, .25, '#192839');
          front(x + .17, 1.85, z + .07, .44, .09, '#526478', null);
          front(x + .7, 1.85, z + .07, .09, .09, i === 4 ? '#ffd46c' : '#69efc3', null);
          front(x + .85, 1.85, z + .07, .07, .09, '#80c7ef', null);
        }
      }
      worktop(.45, .51, 3.95, 1.78, metal);
      monitor(2.58, .7);
      monitor(.79, .7);
      box(.46, 2.25, 0, 1.13, 1.03, 1.07, ...dark);
      box(.55, 2.34, 1.07, .9, .78, .16, ...metal);
      top(.65, 2.42, 1.24, .64, .46, '#263c52');
      chair(2.86, 3.33);
      break;

    case 'repair':
      front(.87, .26, 1.04, 4.12, 1.54, '#4a6272');
      for (let i = 0; i < 8; i++) {
        const x = 1.14 + i * .47;
        front(x, .28, 1.66, .09, .61, '#cfd5cc', null);
        front(x - .06, .29, 1.49, .21, .37, i % 2 ? '#f3a347' : '#e96d44', null);
        if (i % 2) front(x - .12, .29, 2.17, .33, .13, '#cfd5cc', null);
      }
      worktop(.54, .45, 4.7, 1.97, wood);
      top(1.05, .65, 1.08, 3.39, 1.56, '#477f73');
      quadcopter(2.73, 1.44, 1.34);
      box(5.6, 1.86, .12, 1.25, 1.42, 1.1, ...orange);
      for (let i = 0; i < 3; i++) {
        front(5.69, 3.29, .23 + i * .31, 1.07, .24, '#b65437');
        front(5.93, 3.3, .36 + i * .31, .58, .055, '#fae1b1', null);
      }
      box(5.65, 1.91, 1.22, 1.15, 1.32, .1, ...dark);
      box(5.78, 2.07, 1.32, .78, .61, .36, ...metal);
      break;

    case 'operations':
      chair(5.99, 2.42);
      plant(5.75, .86);
      worktop(.83, .6, 4.52, 2.67, wood);
      top(1.05, .8, 1.08, 4.07, 2.22, '#eee1b3');
      top(1.16, .91, 1.09, 3.85, 2, '#b3cc94', null);
      for (let i = 0; i < 5; i++) {
        top(1.47 + .69 * i, .92, 1.1, .07, 1.96, '#f7edc8', null);
      }
      for (const y of [1.4, 2.12, 2.62]) top(1.17, y, 1.11, 3.82, .07, '#f7edc8', null);
      polygon([[1.16,1.38,1.12], [2.21,1.89,1.12], [3.45,1.54,1.12], [5,2.61,1.12],
        [5,2.85,1.12], [3.45,1.78,1.12], [2.21,2.13,1.12], [1.16,1.62,1.12]], '#559ebf', null);
      for (const [x, y] of [[1.87, 1.28], [3.04, 2.34], [4.3, 1.68]]) {
        front(x, y, 1.13, .07, .32, ink, null);
        front(x, y, 1.36, .29, .2, '#e3574a');
      }
      break;

    case 'team':
      top(.76, 1.55, .01, 4.23, 2.39, '#a97555');
      top(.88, 1.68, .02, 3.99, 2.12, '#dfb679', null);
      box(5.56, .64, 0, 1.23, 2.44, .99, ...wood);
      box(5.75, .84, 1, .85, .96, .99, ...dark);
      side(5.74, .95, 1.22, .74, .41, '#172d3c');
      side(5.73, 1.14, 1.22, .29, .2, '#fbebce');
      for (const y of [1.01, 1.23, 1.45]) side(5.72, y, 1.77, .13, .1, '#72cdbc', null);
      for (const y of [2.06, 2.49]) box(5.81, y, 1, .35, .35, .39, '#794f3a', '#fff6e3', '#e6cdb2');
      for (let i = 2; i >= 0; i--) {
        const x = 1.38 + i * 1.06;
        box(x, .49, .12, 1.05, 1.15, .56, ...teal);
        box(x, .48, .67, 1.05, .32, .69, ...teal);
        if (i !== 1) box(x + .18, .83, .68, .66, .22, .51, i ? '#fae49d' : '#ffc5a0', i ? '#dc9e48' : '#cd7154', '#9e5e44');
      }
      for (const x of [4.54, 1.1]) box(x, .55, .14, .29, 1.13, .88, ...teal);
      box(2.09, 2.21, .06, 1.65, .8, .39, ...dark);
      box(1.83, 2.06, .45, 2.12, 1.09, .13, ...wood);
      documents(2.65, 2.2, .59, tags[2]);
      box(2.01, 2.36, .59, .37, .37, .37, '#704833', '#fff2d4', '#dfcab1');
      plant(.53, .73);
      break;

    case 'orders':
      front(1.61, .26, .84, 3.84, 1.74, '#d6b68d');
      for (let i = 0; i < 3; i++) {
        const x = 1.82 + i * 1.17;
        front(x, .27, 2.13, .98, .26, tags[i]);
        for (let j = 0; j <= i; j++) {
          front(x + .04, .28, 1.84 - j * .29, .88, .24, '#fff7d6', null);
          front(x + .17, .29, 1.94 - j * .29, .5, .046, '#897965', null);
        }
      }
      drawers(5.82, .84, 1.5);
      binders(5.89, .98, 1.5, 4);
      box(.77, 1.96, 0, 4.47, 1.11, .92, ...teal);
      box(.66, 1.89, .92, 4.7, 1.25, .15, ...wood);
      for (let i = 0; i < 3; i++) documents(3.99, 2.1, 1.07 + i * .12, tags[i]);
      pens(3.16, 2.26, 1.07);
      documents(1.94, 2.15, 1.07, tags[2]);
      box(.99, 2.23, 1.07, .64, .57, .33, ...dark);
      box(1.19, 2.32, 1.4, .26, .28, .2, ...orange);
      break;

    case 'flights':
      // Sky and ground meet at a tilted horizon on the flight display.
      front(.59, .29, .92, 3.94, 1.76, '#1c2d43');
      front(.76, .3, 1.08, 3.6, 1.44, '#64bce2', null);
      polygon([[.76,.31,1.08], [4.36,.31,1.08], [4.36,.31,2.12], [.76,.31,1.48]], '#aa7352', null);
      for (let i = 0; i < 5; i++) {
        const width = i === 2 ? 1.12 : .58;
        front(2.56 - width / 2, .32, 1.48 + i * .16, width, .049, i === 2 ? '#ffe881' : '#fff7d9', null);
      }
      worktop(.62, .83, 3.8, 1.46, dark);
      top(.84, 1.02, 1.08, 3.36, 1.09, '#233343');
      for (const x of [1.04, 3.38]) {
        box(x, 1.25, 1.1, .57, .58, .1, ...metal);
        box(x + .19, 1.47, 1.2, .16, .16, .45, ...dark);
        box(x + .13, 1.38, 1.64, .31, .27, .17, ...orange);
      }
      for (let i = 0; i < 4; i++) top(1.98 + i * .33, 1.55, 1.1, .2, .21, tags[i], null);
      chair(2.48, 3.27);
      box(4.7, 1.66, .04, 2.26, 2.04, .34, ...metal);
      ring(5.84, 2.68, .4, .94, '#e9e1ba');
      ring(5.84, 2.68, .41, .82, '#53728b', 'top', null);
      quadcopter(5.84, 2.68, .75);
      break;

    case 'fleet':
      drawers(5.82, .48, 1.81);
      top(.49, .78, .01, 4.98, 2.53, '#27384945', null);
      box(.66, .86, .38, 4.94, 2.23, .69, '#e1ebe2', '#c5d5d3', '#9cb3c2');
      box(1.74, .98, 1.07, 2.94, 1.99, .89, '#e6eeea', '#93b8ca', '#5e8fab');
      side(1.73, 1.08, 1.18, 1.78, .63, '#34546c');
      side(1.72, 1.17, 1.28, .52, .42, '#527890', null);
      for (const x of [1.85, 3.24]) {
        front(x, 2.98, 1.15, 1.25, .67, '#35546b');
        front(x + .08, 2.99, 1.25, .35, .48, '#557b91', null);
        front(x + .82, 3.1, .93, .32, .07, ink, null);
      }
      for (const x of [2.19, 4.13]) box(x, 1.1, 1.96, .09, 1.72, .09, ...dark);
      front(.69, 3.1, .65, 4.88, .2, '#248da3', null);
      side(.65, 1.45, .66, 1.11, .25, ink);
      for (const y of [1.01, 2.64]) side(.64, y, .73, .34, .19, '#fff1ad');
      for (const x of [1.65, 4.66]) {
        ring(x, 3.13, .44, .43, '#212e3e', 'front');
        ring(x, 3.14, .44, .24, '#9bb3be', 'front');
        ring(x, 3.15, .44, .09, '#475568', 'front', null);
      }
      for (let i = 0; i < 3; i++) {
        ring(6.28, 3.68, .08 + i * .26, .65, '#1b2839');
        ring(6.28, 3.68, .26 + i * .26, .65, '#3b5061');
        ring(6.28, 3.68, .27 + i * .26, .34, '#172637');
      }
      break;

    case 'agenda':
      front(.72, .28, .36, 4.61, 2.25, '#f9efd5');
      front(.73, .29, 2.17, 4.59, .43, '#297f92');
      for (let i = 0; i < 5; i++) {
        const x = .94 + i * .86;
        front(x + .18, .3, 2.33, .42, .11, '#c5ece4', null);
        for (let j = 0; j < 3; j++) {
          front(x, .31, .52 + j * .54, .72, .44, '#fffbec', '#acb2a8');
          if ((i + j) % 3) front(x + .07, .32, .59 + j * .54, .58, .29, tags[(i + 2 * j) % 5], null);
        }
      }
      plant(5.85, 1.08);
      worktop(1.37, 2.04, 3.46, 1.15, wood);
      binders(3.74, 2.23, 1.07, 3);
      documents(2.47, 2.23, 1.07, tags[4]);
      pens(1.67, 2.38, 1.07);
      break;

    case 'stock': {
      const carton = (x, y, z, width, depth, height) => {
        box(x, y, z, width, depth, height, '#edc589', '#c28b59', '#97633e');
        top(x + width * .42, y, z + height + .01, width * .15, depth, '#ffe3a6', null);
        front(x + .13, y + depth + .01, z + .12, width * .45, height * .38, '#ffe7b9', null);
        front(x + .21, y + depth + .02, z + .23, width * .24, .05, '#7d705a', null);
      };
      for (const x of [5.46, 3.06, .65]) box(x, .42, 0, .15, 1.33, 2.58, ...dark);
      for (let row = 0; row < 3; row++) {
        const z = .1 + row * .82;
        box(.57, .44, z, 5.06, 1.35, .1, ...metal);
        for (let i = 3; i >= 0; i--) {
          if (row === 2 && i === 2) continue;
          carton(.86 + i * 1.18, .67, z + .11, .91, .94, .52 + ((i + row) % 2) * .13);
        }
      }
      box(4.44, 2.5, 0, 2.21, 1.31, .17, ...wood);
      carton(5.61, 2.55, .17, .94, 1.12, .81);
      carton(4.55, 2.56, .17, .97, 1.07, .86);
      carton(4.69, 2.58, 1.03, .77, .84, .61);
      break;
    }
    default:
      return false;
  }
  return true;
}
