use super::*;
use crate::curve_index::index;

pub(crate) const TABLE: &[u8; 98280 * 8] = include_bytes!(concat!(env!("OUT_DIR"), "/mana.bin"));
pub(super) fn bin(id: CardId) -> usize {
    let c = &INFO[id as usize];
    if c.variable || !(1..=5).contains(&c.mv) {
        5
    } else {
        c.mv - 1
    }
}
#[derive(Clone, Copy, Default)]
pub(super) struct Curve(pub [u8; 6]);
impl Curve {
    pub fn add(&mut self, id: CardId) {
        self.0[bin(id)] += 1;
    }
    pub fn replace(mut self, out: CardId, input: CardId) -> Self {
        self.0[bin(out)] -= 1;
        self.add(input);
        self
    }
    pub fn mana(self) -> f64 {
        let i = index(self.0) * 8;
        f32::from_le_bytes(TABLE[i..i + 4].try_into().unwrap()) as f64
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn homogeneous_decks() {
        assert_eq!(Curve([0, 0, 0, 0, 0, 23]).mana(), 0.);
        assert_eq!(Curve([0, 0, 0, 0, 23, 0]).mana(), 0.);
        // Four-drops spend four iff the first 10 (play) or 11 (draw)
        // include >=4 lands and >=1 spell under the hypergeometric law.
        assert!((Curve([0, 0, 0, 23, 0, 0]).mana() - 3.01121025688).abs() < 1e-6);
        assert!(Curve([0, 23, 0, 0, 0, 0]).mana() > Curve([0, 0, 23, 0, 0, 0]).mana());
    }
    #[test]
    fn all_curves_are_distinct_and_bounded() {
        let mut visited = vec![false; 98280];
        for a in 0..=23 {
            for b in 0..=23 - a {
                for c in 0..=23 - a - b {
                    for d in 0..=23 - a - b - c {
                        for e in 0..=23 - a - b - c - d {
                            let counts = [a, b, c, d, e, 23 - a - b - c - d - e];
                            let idx = index(counts);
                            assert!(!visited[idx]);
                            visited[idx] = true;
                            let t4 = Curve(counts).mana();
                            let t5 = f32::from_le_bytes(
                                TABLE[idx * 8 + 4..idx * 8 + 8].try_into().unwrap(),
                            ) as f64;
                            assert!((0.0..=10.).contains(&t4) && (t4..=t4 + 5.).contains(&t5));
                        }
                    }
                }
            }
        }
        assert!(visited.into_iter().all(|v| v));
    }
}
