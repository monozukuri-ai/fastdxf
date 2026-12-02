use super::*;

#[test]
fn r12_dimstyle_uses_105_for_its_handle() {
    for (handle, arrow_block, valid) in [("A0", "", true), ("", "ARR", false)] {
        let table = format!(
            "0\nSECTION\n2\nTABLES\n0\nTABLE\n2\nDIMSTYLE\n\
             0\nDIMSTYLE\n105\n{handle}\n5\n{arrow_block}\n\
             0\nENDTAB\n0\nENDSEC\n0\nEOF\n"
        );
        assert_eq!(Sections::scan(table.as_bytes()).is_ok(), valid);
    }
}

#[test]
fn point_components_must_be_adjacent_after_removing_comments() {
    let line = Line::parse(b"10\n-0e0\n999\ncomment\n20\n+1.25e2\n").unwrap();
    assert_eq!(line.points[0].to_bits(), (-0.0_f64).to_bits());
    assert_eq!(line.points[1], 125.0);
    assert_eq!(line.points[2].to_bits(), 0);
    assert!(Line::parse(b"10\n1\n102\n{APP\n102\n}\n20\n2\n").is_err());
    assert!(Line::parse(b"10\n1\n").is_err());
}

#[test]
fn r12_reserved_model_block_precedes_entities() {
    let data = concat!(
        "0\nSECTION\n2\nBLOCKS\n",
        "0\nBLOCK\n2\n$Paper_Space\n0\nLINE\n10\n8\n20\n9\n0\nENDBLK\n",
        "0\nBLOCK\n2\n$Model_Space\n0\nLINE\n10\n1\n20\n2\n0\nENDBLK\n",
        "0\nENDSEC\n0\nSECTION\n2\nENTITIES\n",
        "0\nLINE\n11\n3\n21\n4\n0\nENDSEC\n0\nEOF\n",
    );
    assert_eq!(
        read_lines(data.as_bytes()).unwrap(),
        [1., 2., 0., 0., 0., 0., 0., 0., 0., 3., 4., 0.]
    );
}

#[test]
fn truncated_entity_sections_require_ezdxf() {
    for ending in ["0\nLINE\n10\n", "0\nEOF\n", "0\nENDSEC\n"] {
        let data = format!("0\nSECTION\n2\nENTITIES\n{ending}");
        assert!(read_lines(data.as_bytes()).is_err());
    }
}

#[test]
fn compiled_points_keep_lookahead_and_stop_at_the_first_eof() {
    use crate::compiled::{compile, Value};
    let source = b"10\n1\n20\n-0.0\n1\n  payload \n0\nEOF\ninvalid group\n";
    let tags = compile(source).unwrap();
    assert_eq!(tags.len(), 3);
    assert!(
        matches!(tags[0], (10, Value::Vertex2([1.0, y])) if y.to_bits() == (-0.0_f64).to_bits())
    );
    assert!(matches!(&tags[1], (1, Value::Text(range)) if &source[range.clone()] == b"  payload "));
}

#[test]
fn compiled_tags_decline_invalid_vertices_and_binary_chunks() {
    use crate::compiled::compile;
    for input in [b"10\n1\n21\n2\n".as_slice(), b"310\nabc\n", b"1004\n+A\n"] {
        assert!(compile(input).is_err());
    }
}
