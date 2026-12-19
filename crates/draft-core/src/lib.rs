//! Synchronous single-pick draft. Seat indices increase to the left.
pub const SEATS: usize = 8;
pub const ROUNDS: usize = 3;
pub type CardId = u16;
pub type Packs<const N: usize> = [[[CardId; N]; SEATS]; ROUNDS];

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Draft<const N: usize> {
    packs: Packs<N>,
    step: usize,
}

#[derive(Debug, PartialEq, Eq)]
pub enum PickError {
    Finished,
    InvalidIndex { seat: usize },
}

impl<const N: usize> Draft<N> {
    pub fn new(packs: Packs<N>) -> Self {
        assert!(N > 0, "empty pack");
        Self { packs, step: 0 }
    }

    pub fn step(&self) -> usize {
        self.step
    }

    pub fn finished(&self) -> bool {
        self.step == ROUNDS * N
    }

    fn origin(&self, seat: usize) -> usize {
        let offset = self.step % N % SEATS;
        if self.step / N == 1 {
            (seat + offset) % SEATS
        } else {
            (seat + SEATS - offset) % SEATS
        }
    }

    pub fn pack(&self, seat: usize) -> Option<&[CardId]> {
        if seat >= SEATS || self.finished() {
            return None;
        }
        Some(&self.packs[self.step / N][self.origin(seat)][..N - self.step % N])
    }

    /// Indices refer to current pack views. Validation precedes all mutations.
    /// Removal moves the last card into the selected slot.
    pub fn advance(&mut self, indices: [usize; SEATS]) -> Result<[CardId; SEATS], PickError> {
        if self.finished() {
            return Err(PickError::Finished);
        }
        let len = N - self.step % N;
        if let Some(seat) = indices.iter().position(|&index| index >= len) {
            return Err(PickError::InvalidIndex { seat });
        }
        let picked = std::array::from_fn(|seat| {
            let origin = self.origin(seat);
            let pack = &mut self.packs[self.step / N][origin];
            pack.swap(indices[seat], len - 1);
            pack[len - 1]
        });
        self.step += 1;
        Ok(picked)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn fixture<const N: usize>() -> Draft<N> {
        Draft::new(std::array::from_fn(|round| {
            std::array::from_fn(|seat| {
                std::array::from_fn(|i| ((round * SEATS + seat) * N + i) as CardId)
            })
        }))
    }

    #[test]
    fn direction_and_wheel() {
        let mut draft = fixture::<14>();
        for expected in [7, 1, 7] {
            let first = draft.pack(0).unwrap()[0];
            for pick in 0..14 {
                let pack = draft.pack(0).unwrap();
                if pick == 1 {
                    assert_eq!(pack[0], first + expected * 14);
                }
                if pick == 8 {
                    assert_eq!(pack[0], first);
                }
                draft.advance([13 - pick; SEATS]).unwrap();
            }
        }
    }

    #[test]
    fn invalid_choice_is_atomic() {
        let mut draft = fixture::<13>();
        let before = draft.clone();
        let mut indices = [0; SEATS];
        indices[7] = 13;
        assert_eq!(
            draft.advance(indices),
            Err(PickError::InvalidIndex { seat: 7 })
        );
        assert_eq!(draft, before);
    }

    #[test]
    fn every_card_picked_once() {
        let mut draft = fixture::<15>();
        let mut cards = Vec::new();
        while !draft.finished() {
            cards.extend(draft.advance([0; SEATS]).unwrap());
        }
        cards.sort_unstable();
        assert_eq!(cards, (0..360).collect::<Vec<_>>());
        assert_eq!(draft.pack(0), None);
        assert_eq!(draft.advance([0; SEATS]), Err(PickError::Finished));
    }
}
