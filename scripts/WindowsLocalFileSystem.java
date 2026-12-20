package local.ustc;

import java.io.FileNotFoundException;
import java.io.IOException;
import java.nio.file.Files;
import java.util.ArrayList;
import org.apache.hadoop.fs.FileStatus;
import org.apache.hadoop.fs.LocalFileSystem;
import org.apache.hadoop.fs.RawLocalFileSystem;
import org.apache.hadoop.fs.Path;
import org.apache.hadoop.fs.permission.FsPermission;
import org.apache.hadoop.util.Shell;

public final class WindowsLocalFileSystem extends LocalFileSystem {
    public WindowsLocalFileSystem() {
        super(new WindowsRaw());
    }

    private static final class WindowsRaw extends RawLocalFileSystem {
        @Override
        public FileStatus[] listStatus(Path path) throws IOException {
            if (!Shell.WINDOWS) {
                return super.listStatus(path);
            }
            FileStatus status = getFileStatus(path);
            if (!status.isDirectory()) {
                return new FileStatus[] { status };
            }
            var result = new ArrayList<FileStatus>();
            try (var files = Files.newDirectoryStream(pathToFile(path).toPath())) {
                for (var child : files) {
                    result.add(getFileStatus(new Path(child.toUri())));
                }
            }
            return result.toArray(new FileStatus[0]);
        }

        @Override
        public FileStatus getFileStatus(Path path) throws IOException {
            FileStatus original = super.getFileStatus(path);
            if (!Shell.WINDOWS) {
                return original;
            }
            var real = pathToFile(path).toPath();
            int ownerBits = (Files.isReadable(real) ? 0400 : 0)
                | (Files.isWritable(real) ? 0200 : 0)
                | (Files.isExecutable(real) ? 0100 : 0);
            return new FileStatus(original.getLen(), original.isDirectory(),
                original.getReplication(), original.getBlockSize(),
                original.getModificationTime(), original.getAccessTime(),
                new FsPermission((short) ownerBits), Files.getOwner(real).getName(),
                "", original.getPath());
        }

        @Override
        public void setPermission(Path path, FsPermission mode) throws IOException {
            if (!Shell.WINDOWS) {
                super.setPermission(path, mode);
            } else if (!Files.exists(pathToFile(path).toPath())) {
                throw new FileNotFoundException(path.toString());
            }
        }
    }
}

