//! Archived openings, sampled independently with replacement.
use draft_core::{CardId, Packs};

const DATA: &[u8] = include_bytes!("../../../data/trk/packs.bin");
pub(crate) const NAMES: &str = include_str!("../../../data/trk/cards.txt");
const BYTES: usize = 14 * size_of::<CardId>();
pub const COUNT: usize = DATA.len() / BYTES;
const _: () = assert!(COUNT > 0 && DATA.len().is_multiple_of(BYTES));

pub struct Sampler(pub u64);

impl Sampler {
    // SplitMix64 with fixed arithmetic for reproducible cross-platform pods.
    pub(crate) fn index(&mut self, n: usize) -> usize {
        self.0 = self.0.wrapping_add(0x9e3779b97f4a7c15);
        let mut z = self.0;
        z = (z ^ (z >> 30)).wrapping_mul(0xbf58476d1ce4e5b9);
        z = (z ^ (z >> 27)).wrapping_mul(0x94d049bb133111eb);
        ((u128::from(z ^ (z >> 31)) * n as u128) >> 64) as usize
    }

    fn pack(&mut self) -> [CardId; 14] {
        let start = self.index(COUNT) * BYTES;
        let mut cards = decode(&DATA[start..start + BYTES]);
        // Source columns are sorted by card name. Avoid bias toward early names.
        for i in (1..14).rev() {
            cards.swap(i, self.index(i + 1));
        }
        cards
    }

    pub fn pod(&mut self) -> Packs<14> {
        std::array::from_fn(|_| std::array::from_fn(|_| self.pack()))
    }
}

fn decode(bytes: &[u8]) -> [CardId; 14] {
    std::array::from_fn(|i| CardId::from_le_bytes([bytes[2 * i], bytes[2 * i + 1]]))
}

pub fn preview(seed: u64) {
    let names: Vec<_> = NAMES.lines().collect();
    println!("TRK PremierDraft | {COUNT} openings | seed={seed}");
    for (r, round) in Sampler(seed).pod().iter().enumerate() {
        for (seat, pack) in round.iter().enumerate() {
            println!(
                "P{} seat {}: {}",
                r + 1,
                seat,
                pack.map(|id| names[id as usize]).join(" | ")
            );
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn all_ids_resolve() {
        let names: Vec<_> = NAMES.lines().collect();
        assert_eq!(names.len(), 341);
        for row in DATA.as_chunks::<BYTES>().0 {
            for id in decode(row) {
                assert!(!names[id as usize].is_empty());
            }
        }
    }

    #[test]
    fn deterministic_real_packs() {
        let mut sampler = Sampler(42);
        let pod = sampler.pod();
        assert_eq!(pod, Sampler(42).pod());
        assert_ne!(pod, sampler.pod());
        let mut first = pod[0][0];
        first.sort_unstable();
        assert!(
            DATA.as_chunks::<BYTES>()
                .0
                .iter()
                .any(|row| decode(row) == first)
        );
    }
}
