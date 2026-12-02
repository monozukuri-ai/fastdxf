//! Full-document tags for ezdxf 1.4.5. Text ranges refer to the input buffer
//! (UTF-8 with Python surrogatepass, universal newlines already applied).
use crate::tags::{number, Tag, Tags};
use crate::UseEzdxf;
use std::ops::Range;

pub enum Value {
    Text(Range<usize>),
    Integer(i64),
    Float(f64),
    Vertex2([f64; 2]),
    Vertex3([f64; 3]),
    Binary(Vec<u8>),
    // Python also accepts arbitrary-size integers, Unicode digits, underscores
    // and, for integer groups, decimal floats written by some CAD programs.
    IntegerLiteral(Range<usize>),
    FloatLiteral(Range<usize>),
    VertexLiteral(Box<[Range<usize>]>),
}

fn span(tag: Tag<'_>) -> Range<usize> {
    tag.value_start..tag.value_start + tag.value.len()
}

fn binary(text: &[u8]) -> Result<Vec<u8>, UseEzdxf> {
    let (pairs, remainder) = text.as_chunks::<2>();
    if !remainder.is_empty() {
        return Err(UseEzdxf);
    }
    pairs
        .iter()
        .map(|&[hi, lo]| {
            let hi = char::from(hi).to_digit(16).ok_or(UseEzdxf)?;
            let lo = char::from(lo).to_digit(16).ok_or(UseEzdxf)?;
            Ok((hi * 16 + lo) as u8)
        })
        .collect()
}

fn vertex(x: Tag<'_>, y: Tag<'_>, z: Option<Tag<'_>>) -> Value {
    if let (Ok(x), Ok(y)) = (number(x.value), number(y.value)) {
        match z {
            None => return Value::Vertex2([x, y]),
            Some(z) => {
                if let Ok(z) = number(z.value) {
                    return Value::Vertex3([x, y, z]);
                }
            }
        }
    }
    Value::VertexLiteral([x, y].into_iter().chain(z).map(span).collect())
}

/// Compile all groups in order, including unmanaged sections and application data.
pub fn compile(bytes: &[u8]) -> Result<Vec<(i32, Value)>, UseEzdxf> {
    if bytes.starts_with(b"AutoCAD Binary DXF") {
        return Err(UseEzdxf);
    }
    let mut tags = Tags::new(bytes);
    let mut output = Vec::new();
    let mut current = tags.next()?;
    while let Some(tag) = current {
        let code = tag.code;
        let value = match code {
            10..=18 | 110..=112 | 210..=213 | 1010..=1013 => {
                let Some(y) = tags.next()? else { break };
                if y.code != code + 10 {
                    return Err(UseEzdxf);
                }
                // The upstream compiler looks one group ahead even for a 2D point.
                let Some(next) = tags.next()? else { break };
                let z = (next.code == code + 20).then_some(next);
                output.push((code, vertex(tag, y, z)));
                current = if z.is_some() {
                    tags.next()?
                } else {
                    Some(next)
                };
                continue;
            }
            310..=319 | 1004 => Value::Binary(binary(tag.value)?),
            60..=79
            | 90..=99
            | 160..=179
            | 270..=299
            | 370..=389
            | 400..=409
            | 420..=429
            | 440..=459
            | 1060..=1071 => number(tag.value)
                .map(Value::Integer)
                .unwrap_or_else(|_| Value::IntegerLiteral(span(tag))),
            10..=59 | 110..=149 | 210..=239 | 460..=469 | 1010..=1059 => number(tag.value)
                .map(Value::Float)
                .unwrap_or_else(|_| Value::FloatLiteral(span(tag))),
            _ => Value::Text(span(tag)),
        };
        output.push((code, value));
        if code == 0 && tag.value == b"EOF" {
            break;
        }
        current = tags.next()?;
    }
    Ok(output)
}
