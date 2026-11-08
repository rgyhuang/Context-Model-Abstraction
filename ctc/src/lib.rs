//! ctc: a PPM-style context-model compressor used as a test bed for
//! game-style information abstraction of contexts (15-888 course project).

pub mod codec;
pub mod coder;
pub mod counts;
pub mod eval;
pub mod memory;
pub mod model;
pub mod reduce;

/// Git revision the binary was built from ("-dirty" if tracked files differed).
pub const GIT_REV: &str = env!("CTC_GIT_REV");
