//! Independent attacks against fixed opponents, before either side casts another spell.
use crate::deck::INFO;
use std::sync::LazyLock;

pub const WIDTH: usize = 18;
const FLY: u16 = 1;
const REACH: u16 = 2;
const TRAMPLE: u16 = 4;
const MENACE: u16 = 8;
const TOUCH: u16 = 16;
const FIRST: u16 = 32;
const DOUBLE: u16 = 64;
const WALL: u16 = 128;
const ART: u16 = 256;
const NO_BLOCK: u16 = 512;
const PACK: u16 = 1024;
const UNBLOCKABLE: u16 = 2048;
const EVASION: u16 = FLY | TRAMPLE | MENACE | UNBLOCKABLE;

#[derive(Clone, Copy, Default, Debug)]
struct Body {
    p: u8,
    t: u8,
    flags: u16,
}
const fn body(p: u8, t: u8, flags: u16) -> Body {
    Body { p, t, flags }
}
impl Body {
    fn has(self, flags: u16) -> bool {
        self.flags & flags != 0
    }
    fn damage(self) -> u8 {
        self.p * (1 + u8::from(self.has(DOUBLE)))
    }
}
struct Spec {
    unit: Option<Body>,
    token: Option<Body>,
}
static SPECS: LazyLock<Vec<Spec>> = LazyLock::new(|| {
    let mut rows = include_str!("../../../data/trk/combat.tsv").lines();
    INFO.iter()
        .map(|f| {
            let mut row = rows.next().unwrap().split('\t');
            assert_eq!(row.next(), Some(f.name));
            let toughness = row.next().unwrap();
            let token: u8 = row.next().unwrap().parse().unwrap();
            let flags = row
                .next()
                .unwrap()
                .chars()
                .filter(|&x| x != '-')
                .fold(0, |a, x| a | (1 << "FRTMDSXVABP".find(x).unwrap()));
            let unit = (toughness != "-").then(|| {
                body(
                    f.power - token,
                    if toughness == "*" {
                        0
                    } else {
                        toughness.parse().unwrap()
                    },
                    flags,
                )
            });
            let token = match token {
                0 => None,
                2 => Some(body(2, 1, 0)),
                p => Some(body(
                    p,
                    p,
                    if p == 3 || f.name == "Assembly Specialist" {
                        ART
                    } else {
                        0
                    },
                )),
            };
            Spec { unit, token }
        })
        .collect()
});

const SMALL: Body = body(2, 2, 0);
const MID: Body = body(3, 3, 0);
const LARGE: Body = body(4, 4, 0);
const ONE: Body = body(1, 1, 0);
const AIR: Body = body(2, 2, FLY);
const BOARDS: [&[Body]; 6] = [
    &[SMALL],
    &[SMALL, MID],
    &[LARGE, MID],
    &[ONE, ONE, ONE, SMALL],
    &[AIR, body(2, 4, REACH)],
    &[MID, MID, LARGE, AIR],
];

// Defender minimizes face damage, then own losses, then maximizes attacker losses.
#[derive(Clone, Copy, Default, Debug, Eq, PartialEq, Ord, PartialOrd)]
struct ResultLine {
    damage: u8,
    lost: u8,
    survived: u8,
}

fn fight(a: Body, blockers: &[Body], mut mask: u32) -> ResultLine {
    if mask == 0 {
        return ResultLine {
            damage: a.damage(),
            lost: 0,
            survived: 1,
        };
    }
    // The fixed side has no strike/deathtouch. Assign lethal in supplied order.
    let mut early = 0;
    let mut total = 0;
    let mut early_touch = false;
    let mut touch = false;
    let mut lethal = 0;
    let mut lost = 0;
    let mut second_lost = 0;
    while mask != 0 {
        let b = blockers[mask.trailing_zeros() as usize];
        mask &= mask - 1;
        let need = if a.has(TOUCH) { 1 } else { b.t };
        lethal += need;
        if b.has(FIRST | DOUBLE) {
            early += b.p;
            early_touch |= b.has(TOUCH) && b.p > 0;
        }
        if (!b.has(FIRST) || b.has(DOUBLE)) && !(a.has(FIRST | DOUBLE) && a.p >= lethal) {
            total += b.p;
            touch |= b.has(TOUCH) && b.p > 0;
        }
        if lethal <= a.p {
            lost += 1;
        }
        if lethal <= a.damage() {
            second_lost += 1;
        }
    }
    let first_dead = early >= a.t || early_touch;
    let alive = !first_dead && early + total < a.t && !touch;
    let hits = if first_dead {
        0
    } else {
        1 + u8::from(a.has(DOUBLE))
    };
    if hits == 0 {
        lost = 0
    }
    if hits == 2 {
        lost = second_lost;
    }
    ResultLine {
        damage: if a.has(TRAMPLE) {
            (a.p * hits).saturating_sub(lethal)
        } else {
            0
        },
        lost,
        survived: alive.into(),
    }
}

fn defend(attack: &[Body], defense: &[Body], free: u32) -> ResultLine {
    let Some((&a, rest)) = attack.split_first() else {
        return ResultLine::default();
    };
    let mut legal = if a.has(UNBLOCKABLE) { 0 } else { free };
    if a.has(FLY) {
        for (i, b) in defense.iter().enumerate() {
            if !b.has(FLY | REACH) {
                legal &= !(1 << i);
            }
        }
    }
    let mut group = legal;
    let mut best = ResultLine {
        damage: u8::MAX,
        ..Default::default()
    };
    loop {
        if !a.has(MENACE) || group.count_ones() != 1 {
            let mut r = fight(a, defense, group);
            if r.damage <= best.damage {
                let tail = defend(rest, defense, free ^ group);
                r.damage += tail.damage;
                r.lost += tail.lost;
                r.survived += tail.survived;
                best = best.min(r);
            }
        }
        if group == 0 {
            break;
        }
        group = (group - 1) & legal;
    }
    best
}
fn battle(a: &[Body], b: &[Body], disable: usize) -> ResultLine {
    let all = (1u32 << b.len()) - 1;
    if disable == 0 {
        return defend(a, b, all);
    }
    // Attacker chooses which blockers to disable before defense.
    (0..=all)
        .filter(|m| m.count_ones() as usize == b.len().saturating_sub(disable))
        .map(|m| defend(a, b, m))
        .max()
        .unwrap()
}

#[derive(Clone, Copy, Default, Hash, PartialEq, Eq)]
pub struct Board {
    ids: [u16; 10],
    len: u8,
    pub colors: u8,
}
impl Board {
    pub fn add(&mut self, id: u16) {
        // At most ten mana spent, minimum one mana per card.
        self.ids[self.len as usize] = id;
        self.len += 1;
    }
    pub fn canonicalize(&mut self) {
        self.ids[..self.len as usize].sort_unstable();
    }
    pub fn evaluate(self) -> [u8; WIDTH] {
        let ids = &self.ids[..self.len as usize];
        let count = |name: &str| {
            ids.iter()
                .filter(|&&id| INFO[id as usize].name == name)
                .count() as u8
        };
        let mut units = Vec::with_capacity(ids.len() * 2);
        for &id in ids {
            let spec = &SPECS[id as usize];
            if let Some(mut u) = spec.unit {
                match INFO[id as usize].name {
                    "Captain Pike, Fullness of Time" => {
                        u.p = self.colors;
                        u.t = self.colors;
                    }
                    "The Traveler" => u.p = self.colors,
                    _ => {}
                }
                units.push((u, INFO[id as usize].name));
            }
            if let Some(t) = spec.token {
                units.push((t, ""))
            }
        }
        let artifacts = units.iter().filter(|(u, _)| u.has(ART)).count() as u8;
        let locutus = count("Locutus, the One Who Speaks");
        let picard = count("Captain Jean-Luc Picard");
        let assault = count("Assault Drone");
        let sarcophagus = count("Sarcophagus, Ship of the Dead");
        let double = count("Primary Unimatrix Adjunct") > 0;
        for (u, name) in &mut units {
            if *name == "Collective Drone" {
                u.p = artifacts;
            }
            if u.has(ART) {
                u.p += locutus + assault;
                u.t += locutus;
                if double {
                    u.flags |= DOUBLE;
                }
            }
            let bonus = picard - u8::from(*name == "Captain Jean-Luc Picard");
            u.p += bonus + sarcophagus;
            u.t += bonus;
        }
        let defenders: Vec<_> = units
            .iter()
            .filter(|(u, _)| !u.has(NO_BLOCK))
            .map(|x| x.0)
            .collect();
        // Next combat, no new spell: Spanner Jockey still has defender.
        for _ in 0..count("L'Rell, Fierce Visionary") {
            units.push((body(2, 1, 0), ""))
        }
        let mut power: u8 = units.iter().map(|x| x.0.p).sum();
        units.retain(|(u, _)| !u.has(WALL));
        if units.len() == 1 && units[0].0.has(PACK) {
            units.clear();
        }
        for _ in 0..count("Cantankerous Captain") {
            if let Some((u, _)) = units
                .iter_mut()
                .max_by_key(|(u, _)| (!u.has(MENACE | FLY), u.p))
            {
                u.p += 1;
                power += 1;
                if power >= 8 {
                    u.flags |= MENACE
                }
            }
        }
        let mut disable = 0;
        if power >= 8 {
            disable = count("La'An Noonien-Singh, Security") as usize;
            for (u, name) in &mut units {
                match *name {
                    "Worf, Honor-Bound Warrior" => u.p *= 2,
                    "Tactical Officer" => u.p += 1,
                    _ => {}
                }
            }
        }
        let attack: Vec<_> = units.iter().map(|x| x.0).collect();
        let mut ground = attack.clone();
        for u in &mut ground {
            u.flags &= !EVASION;
        }
        let mut out = [0; WIDTH];
        for (i, b) in BOARDS.iter().enumerate() {
            let r = battle(&attack, b, disable);
            out[i] = r.damage;
            out[6 + i] = b.iter().map(|u| u.p).sum::<u8>() - battle(b, &defenders, 0).damage;
            if i == 1 {
                out[12] = r.damage - battle(&ground, b, 0).damage;
                out[13] = r.survived;
                out[14] = r.lost;
            }
        }
        out[15] = attack.iter().map(|u| u.damage()).sum();
        out[16] = 5 - battle(&[body(5, 5, TRAMPLE)], &defenders, 0).damage;
        out[17] = 3 - battle(&[body(3, 3, MENACE)], &defenders, 0).damage;
        out
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn equal_power_different_breakthrough() {
        let blockers = [MID, MID];
        for (team, expected) in [
            (vec![MID; 2], 0),
            (vec![body(3, 3, FLY); 2], 6),
            (vec![body(3, 3, MENACE); 2], 3),
            (vec![body(6, 6, TRAMPLE)], 0),
            (vec![SMALL; 3], 2),
            (vec![MID, body(3, 3, UNBLOCKABLE)], 3),
        ] {
            assert_eq!(battle(&team, &blockers, 0).damage, expected);
        }
    }

    #[test]
    fn reach_and_disable() {
        assert_eq!(battle(&[AIR], &[body(2, 4, REACH)], 0).damage, 0);
        assert_eq!(battle(&[AIR], &[body(2, 4, REACH)], 1).damage, 2);
        assert_eq!(battle(&[body(3, 2, MENACE)], &[MID, ONE], 1).damage, 3);
    }

    #[test]
    fn combat_steps() {
        let first = body(2, 1, FIRST);
        assert_eq!(
            battle(&[first], &[SMALL], 0),
            ResultLine {
                damage: 0,
                lost: 1,
                survived: 1
            }
        );
        assert_eq!(battle(&[SMALL], &[first], 0).lost, 0);
        assert_eq!(battle(&[body(2, 1, DOUBLE)], &[LARGE], 0).lost, 1);
        assert_eq!(battle(&[body(2, 1, DOUBLE)], &[LARGE], 0).survived, 0);
        assert_eq!(
            battle(&[body(3, 3, DOUBLE | TRAMPLE)], &[LARGE], 0).damage,
            2
        );
        assert_eq!(
            battle(&[body(4, 4, TOUCH | TRAMPLE)], &[MID, MID], 0).damage,
            2
        );
        assert_eq!(battle(&[LARGE], &[body(1, 1, TOUCH)], 0).survived, 0);
    }

    fn table(names: &[&str]) -> [u8; WIDTH] {
        let mut board = Board::default();
        for &n in names {
            board.add(INFO.iter().position(|f| f.name == n).unwrap() as u16);
        }
        board.canonicalize();
        board.evaluate()
    }

    #[test]
    fn artifact_buffs_and_tokens() {
        let result = table(&[
            "Assembly Specialist",
            "Primary Unimatrix Adjunct",
            "Locutus, the One Who Speaks",
        ]);
        assert_eq!(result[15], 18);
        assert_eq!(result[1], 8);
        assert_eq!(table(&["Boarding Action"])[15], 2);
    }

    #[test]
    fn conditional_block_denial() {
        let result = table(&["La'An Noonien-Singh, Security", "Dominion Assault Force"]);
        assert_eq!(result[1], 4);
        assert_eq!(result[12], 4);
        assert_eq!(
            table(&["La'An Noonien-Singh, Security", "Munitions Enthusiast"])[12],
            0
        );
        assert_eq!(table(&["Storied Veteran"])[6], 0);
        assert_eq!(table(&["Starfleet Spanner Jockey"])[15], 0);
    }
}
