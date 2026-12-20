import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.charset.StandardCharsets;
import org.apache.poi.hwpf.extractor.WordExtractor;

public class LegacyDocExtractor {
    public static void main(String[] args) throws IOException {
        if (args.length != 2) {
            throw new IllegalArgumentException("expected manifest and output directory");
        }
        var output = Path.of(args[1]);
        for (String line : Files.readAllLines(Path.of(args[0]), StandardCharsets.UTF_8)) {
            int separator = line.indexOf('\t');
            String identifier = line.substring(0, separator);
            Path source = Path.of(line.substring(separator + 1));
            try (var stream = Files.newInputStream(source); var document = new WordExtractor(stream)) {
                Files.writeString(output.resolve(identifier + ".txt"), document.getText(), StandardCharsets.UTF_8);
            } catch (Exception error) {
                Files.writeString(output.resolve(identifier + ".error"),
                    error.getClass().getSimpleName() + ": " + error.getMessage(), StandardCharsets.UTF_8);
            }
        }
    }
}
