//! One flushed line per observation, one card ID per answer. No model I/O in draft-core.
use crate::trk;
use draft_core::{CardId, Draft, SEATS};
use std::io::{self, BufRead, Write};

pub fn run(seed: u64, input: impl BufRead, mut output: impl Write) -> io::Result<()> {
    let mut draft = Draft::new(trk::Sampler(seed).pod());
    let mut answers = input.lines();
    while let Some(pack) = draft.pack(0) {
        writeln!(output, "{pack:?}")?;
        output.flush()?;
        let Some(answer) = answers.next() else { break };
        let id = answer?.trim().parse::<CardId>().ok();
        let index = pack.iter().position(|&x| Some(x) == id).ok_or_else(|| {
            io::Error::new(
                io::ErrorKind::InvalidInput,
                "expected a card ID in this pack",
            )
        })?;
        let mut choices = [0; SEATS];
        choices[0] = index;
        draft.advance(choices).expect("validated indices");
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn rejects_unknown_card() {
        let mut out = Vec::new();
        let err = run(42, &b"65535\n"[..], &mut out).unwrap_err();
        assert_eq!(err.kind(), io::ErrorKind::InvalidInput);
        assert_eq!(out.iter().filter(|&&b| b == b'\n').count(), 1);
    }
}
