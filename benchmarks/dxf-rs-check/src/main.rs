use dxf::{entities::EntityType, Drawing};
use std::{
    env,
    error::Error,
    io::{self, Write},
};

fn main() -> Result<(), Box<dyn Error>> {
    let path = env::args_os().nth(1).ok_or("missing path")?;
    let drawing = Drawing::load_file(path)?;
    let mut out = io::BufWriter::new(io::stdout().lock());
    for entity in drawing.entities().filter(|e| !e.common.is_in_paper_space) {
        if let EntityType::Line(line) = &entity.specific {
            for p in [&line.p1, &line.p2] {
                for value in [p.x, p.y, p.z] {
                    out.write_all(&value.to_le_bytes())?;
                }
            }
        }
    }
    out.flush()?;
    Ok(())
}
